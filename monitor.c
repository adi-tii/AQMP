#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <time.h>
#include <sys/time.h>
#include <sys/socket.h>
#include <sys/select.h>
#include <arpa/inet.h>
#include <errno.h>
#include <signal.h>
#include <stdint.h>
#include <limits.h>
#include <math.h>

#include "protocol.h"

#define INTERVAL_MS   250
#define TIMEOUT_MS    1000
#define WARMUP_PKTS   30
#define PENDING_SIZE  16

// Shared caps keep the comparison focused on the pacing decisions.
#define DECISION_WINDOW          20
#define DECISION_INTERVAL        10
#define LOSS_THRESHOLD           0.15
#define GAP_TREND_THRESHOLD_MS   150.0
#define BACKOFF_MULTIPLIER       1.5
#define RECOVERY_MULTIPLIER      0.9
#define MIN_INTERVAL_MS          250
#define MAX_INTERVAL_MS          2000
#define CLEAN_STREAK_TO_RECOVER  10

typedef enum { MODE_BASELINE, MODE_FEEDBACK, MODE_NAIVE } SenderMode;

typedef enum { SLOT_EMPTY, SLOT_PENDING, SLOT_MATCHED, SLOT_LOST } SlotState;

typedef struct {
    int       seq;
    long long send_ts_ns;
    int       interval_ms_at_send;   // what interval we were using when we sent this
    double    rtt_ms;                // valid only if state == SLOT_MATCHED
    uint32_t  recv_bitmap;           // valid only for a matched reply
    int       bitmap_anchor;
    float     uplink_gap_ms;         // valid only in feedback mode + MATCHED
    SlotState state;
} PendingSlot;

// ---- Stage 2: per-resolved-packet outcome, for the decision engine ----
// Missing receipt evidence stays unknown. The policy can still back off
// conservatively when there are too many unknown outcomes.
typedef enum { OUTCOME_UNKNOWN, OUTCOME_MATCHED, OUTCOME_DOWNLINK_LOST } Outcome;

typedef struct {
    int     seq;
    Outcome outcome;
    float   gap_ms;       // only meaningful if outcome == OUTCOME_MATCHED
} OutcomeRecord;

typedef struct {
    OutcomeRecord history[DECISION_WINDOW];
    int           head;          // next slot to write (circular)
    int           filled;        // how many valid entries so far (caps at DECISION_WINDOW)
    int           since_last_decision;
    int           clean_streak;  // consecutive decision-windows with no backoff trigger
} DecisionEngine;

void decision_engine_init(DecisionEngine *de) {
    memset(de, 0, sizeof(*de));
}

void decision_engine_record(DecisionEngine *de, int seq, Outcome outcome, float gap_ms) {
    int idx = de->head;
    de->history[idx].seq     = seq;
    de->history[idx].outcome = outcome;
    de->history[idx].gap_ms  = gap_ms;
    de->head = (de->head + 1) % DECISION_WINDOW;
    if (de->filled < DECISION_WINDOW) de->filled++;
    de->since_last_decision++;
}

// Looks back over the window and decides: -1 = back off, 0 = hold, +1 = try recovering.
// Also fills in human-readable reason for logging.
int decision_engine_evaluate(DecisionEngine *de, SenderMode mode,
                             char *reason, size_t length) {
    if (de->filled < DECISION_WINDOW) {
        snprintf(reason, length, "warmup");
        return 0;
    }

    int unknown = 0, downlink = 0;
    double gap_sum[2] = {0};
    int gap_count[2] = {0};
    for (int i = 0; i < DECISION_WINDOW; i++) {
        const OutcomeRecord *record = &de->history[(de->head + i) % DECISION_WINDOW];
        unknown += record->outcome == OUTCOME_UNKNOWN;
        downlink += record->outcome == OUTCOME_DOWNLINK_LOST;
        if (record->outcome == OUTCOME_MATCHED && isfinite(record->gap_ms)) {
            int half = i / (DECISION_WINDOW / 2);
            gap_sum[half] += record->gap_ms;
            gap_count[half]++;
        }
    }

    int counted_losses = mode == MODE_NAIVE ? unknown + downlink : unknown;
    if ((double)counted_losses / DECISION_WINDOW > LOSS_THRESHOLD) {
        de->clean_streak = 0;
        snprintf(reason, length, "BACKOFF: %d/%d counted timeouts (%d unknown, %d reply)",
                 counted_losses, DECISION_WINDOW, unknown, downlink);
        return -1;
    }

    double trend = 0;
    if (gap_count[0] && gap_count[1]) {
        trend = gap_sum[1] / gap_count[1] - gap_sum[0] / gap_count[0];
    }
    if (trend > GAP_TREND_THRESHOLD_MS) {
        de->clean_streak = 0;
        snprintf(reason, length, "BACKOFF: gap trend %.1f ms", trend);
        return -1;
    }

    if (unknown || downlink) {
        de->clean_streak = 0;
        snprintf(reason, length, "HOLD: %d unknown, %d reply timeouts", unknown, downlink);
        return 0;
    }

    if (++de->clean_streak >= CLEAN_STREAK_TO_RECOVER) {
        de->clean_streak = 0;
        snprintf(reason, length, "RECOVER: clean windows");
        return 1;
    }
    snprintf(reason, length, "HOLD: clean window");
    return 0;
}

int adjusted_interval(int interval, int action) {
    if (action < 0) {
        int next = (int)(interval * BACKOFF_MULTIPLIER);
        return next > MAX_INTERVAL_MS ? MAX_INTERVAL_MS : next;
    }
    if (action > 0) {
        int next = (int)(interval * RECOVERY_MULTIPLIER);
        return next < MIN_INTERVAL_MS ? MIN_INTERVAL_MS : next;
    }
    return interval;
}

static volatile sig_atomic_t stop_requested = 0;
void handle_sigint(int sig) { (void)sig; stop_requested = 1; }

long long mono_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000000000LL + ts.tv_nsec;
}

double wall_time_now(void) {
    struct timeval tv;
    gettimeofday(&tv, NULL);
    return tv.tv_sec + tv.tv_usec / 1e6;
}

// Given the most recent bitmap we've received (anchored at most_recent_seq),
// was `seq` confirmed received by the server? Bitmap bit i corresponds to
// (most_recent_seq - i); only valid for i in [0,31].
int bitmap_confirms_seq(uint32_t bitmap, int most_recent_seq, int seq) {
    int age = most_recent_seq - seq;
    if (age < 0 || age >= 32) return 0; // out of window, can't say -- treat as not confirmed
    return (bitmap >> age) & 1u;
}

void emit_row(SenderMode mode, int seq, long long t_start_ns, PendingSlot *slot,
              double *min_rtt, int *consec_lost,
              DecisionEngine *de, uint32_t most_recent_bitmap, int most_recent_bitmap_seq) {
    double wall    = wall_time_now();
    double elapsed = (slot->send_ts_ns - t_start_ns) / 1e6;

    if (slot->state == SLOT_MATCHED) {
        double rtt = slot->rtt_ms;
        if (rtt < *min_rtt) *min_rtt = rtt;
        double qd = rtt - *min_rtt;
        const char *status = (seq < WARMUP_PKTS) ? "WARMUP" : "STEADY";

        if (mode == MODE_BASELINE) {
            printf("%.6f,%d,%.1f,%.1f,%.1f,%.1f,%d,%s\n",
                   wall, seq, elapsed, rtt, *min_rtt, qd,
                   slot->interval_ms_at_send, status);
        } else {
            printf("%.6f,%d,%.1f,%.1f,%.1f,%.1f,%d,%08x,%.1f,%s,,%d\n",
                   wall, seq, elapsed, rtt, *min_rtt, qd,
                   slot->interval_ms_at_send, slot->recv_bitmap,
                   slot->uplink_gap_ms, status, slot->bitmap_anchor);
            decision_engine_record(de, seq, OUTCOME_MATCHED, slot->uplink_gap_ms);
        }
        *consec_lost = 0;

    } else if (slot->state == SLOT_LOST) {
        (*consec_lost)++;
        const char *status = (*consec_lost >= 3) ? "DISCONNECTED" : "LOST";

        if (mode == MODE_BASELINE) {
            printf("%.6f,%d,%.1f,-1,%.1f,-1,%d,%s\n",
                   wall, seq, elapsed, *min_rtt,
                   slot->interval_ms_at_send, status);
        } else {
            // classify: did a later bitmap confirm the server actually got this seq?
            int confirmed = bitmap_confirms_seq(most_recent_bitmap, most_recent_bitmap_seq, seq);
            Outcome o = confirmed ? OUTCOME_DOWNLINK_LOST : OUTCOME_UNKNOWN;
            const char *dir = confirmed ? "downlink" : "unknown";
            printf("%.6f,%d,%.1f,-1,%.1f,-1,%d,%08x,,%s,%s,%d\n",
                   wall, seq, elapsed, *min_rtt, slot->interval_ms_at_send,
                   most_recent_bitmap, status, dir, most_recent_bitmap_seq);
            decision_engine_record(de, seq, o, 0.0f);
        }

    } else { // SLOT_PENDING at shutdown
        if (mode == MODE_BASELINE) {
            printf("%.6f,%d,%.1f,-1,%.1f,-1,%d,INCOMPLETE\n",
                   wall, seq, elapsed, *min_rtt, slot->interval_ms_at_send);
        } else {
            printf("%.6f,%d,%.1f,-1,%.1f,-1,%d,,,INCOMPLETE,,\n",
                   wall, seq, elapsed, *min_rtt, slot->interval_ms_at_send);
        }
    }
    fflush(stdout);
}

// Returns true when a datagram was consumed, including rejected datagrams.
static int receive_reply(int fd, PendingSlot *pending, int next_seq,
                         uint32_t *bitmap, int *anchor) {
    unsigned char bytes[ACK_SIZE + 1];
    ssize_t length = recv(fd, bytes, sizeof(bytes), MSG_DONTWAIT);
    if (length < 0) {
        if (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) perror("recv");
        return 0;
    }
    if (length != ACK_SIZE || read_u32(bytes) != WIRE_MAGIC) return 1;

    uint32_t seq = read_u32(bytes + 4);
    uint32_t received_anchor = read_u32(bytes + 8);
    if (seq >= (uint32_t)next_seq || received_anchor >= (uint32_t)next_seq ||
        received_anchor < seq) return 1;

    uint32_t received = read_u32(bytes + 12);
    uint32_t age = received_anchor - seq;
    if (!(received & 1u) || (age < BITMAP_WIDTH && !(received & (1u << age)))) {
        return 1;
    }

    PendingSlot *slot = &pending[seq % PENDING_SIZE];
    if (slot->seq == (int)seq && (uint32_t)slot->send_ts_ns != read_u32(bytes + 24)) {
        return 1;
    }
    merge_receipts(bitmap, anchor, received, (int)received_anchor);
    if (slot->seq != (int)seq || slot->state != SLOT_PENDING) return 1;

    double rtt_ms = (mono_ns() - slot->send_ts_ns) / 1e6;
    if (rtt_ms > TIMEOUT_MS) return 1;

    uint64_t encoded_gap = read_u64(bytes + 16);
    slot->rtt_ms = rtt_ms;
    slot->recv_bitmap = received;
    slot->bitmap_anchor = received_anchor;
    // Offset encoding supports signed gap samples without wire-native floats.
    slot->uplink_gap_ms = encoded_gap <= UINT64_C(2000000000)
                        ? (encoded_gap - 1000000000.0) / 1000.0 : NAN;
    slot->state = SLOT_MATCHED;
    return 1;
}

void print_usage(const char *prog) {
    fprintf(stderr, "Usage: %s <server_ip> [--mode=baseline|feedback|naive]\n", prog);
    fprintf(stderr, "  baseline: fixed 250ms rate, no adaptation (reference point)\n");
    fprintf(stderr, "  feedback: adapts using direction-aware loss classification\n");
    fprintf(stderr, "  naive:    adapts using total loss rate only, no direction awareness\n");
    fprintf(stderr, "  default mode is baseline\n");
}

int main(int argc, char *argv[]) {
    if (argc < 2) {
        print_usage(argv[0]);
        return 1;
    }
    const char *ip = argv[1];
    SenderMode mode = MODE_BASELINE;

    for (int i = 2; i < argc; i++) {
        if (strcmp(argv[i], "--mode=baseline") == 0) {
            mode = MODE_BASELINE;
        } else if (strcmp(argv[i], "--mode=feedback") == 0) {
            mode = MODE_FEEDBACK;
        } else if (strcmp(argv[i], "--mode=naive") == 0) {
            mode = MODE_NAIVE;
        } else {
            fprintf(stderr, "Unknown argument: %s\n", argv[i]);
            print_usage(argv[0]);
            return 1;
        }
    }

    int sd = socket(AF_INET, SOCK_DGRAM, 0);
    if (sd < 0) { perror("socket"); exit(1); }

    struct sockaddr_in srv;
    memset(&srv, 0, sizeof(srv));
    srv.sin_family = AF_INET;
    srv.sin_port   = htons(PORT);
    if (inet_pton(AF_INET, ip, &srv.sin_addr) != 1) {
        fprintf(stderr, "Invalid IP address: %s\n", ip);
        exit(1);
    }
    if (connect(sd, (struct sockaddr *)&srv, sizeof(srv)) < 0) {
        perror("connect");
        close(sd);
        return 1;
    }

    signal(SIGINT, handle_sigint);
    signal(SIGTERM, handle_sigint);

    PendingSlot pending[PENDING_SIZE];
    memset(pending, 0, sizeof(pending));
    for (int i = 0; i < PENDING_SIZE; i++) pending[i].seq = -1;

    double    min_rtt        = 1e9;
    int       next_seq       = 0;
    int       next_to_log    = 0;
    int       consec_lost    = 0;
    int       current_interval_ms = INTERVAL_MS;
    long long t_start_ns     = mono_ns();
    long long next_send_ns   = t_start_ns;

    DecisionEngine de;
    decision_engine_init(&de);
    uint32_t most_recent_bitmap     = 0;
    int      most_recent_bitmap_seq = -1;

    if (mode == MODE_BASELINE) {
        printf("wall_time,seq,elapsed_ms,rtt_ms,min_rtt_ms,queue_depth_ms,interval_ms,status\n");
    } else {
        printf("wall_time,seq,elapsed_ms,rtt_ms,min_rtt_ms,queue_depth_ms,interval_ms,recv_bitmap_hex,uplink_gap_ms,status,direction,bitmap_anchor\n");
    }
    fflush(stdout);

    while (!stop_requested) {
        long long now = mono_ns();

        // ---- 1. Send next probe if scheduled ----
        if (now >= next_send_ns) {
            int slot_idx = next_seq % PENDING_SIZE;

            if (pending[slot_idx].state != SLOT_EMPTY) {
                fprintf(stderr, "Probe ring full at seq %d; stopping to preserve existing rows\n",
                        next_seq);
                close(sd);
                return 1;
            }

            if (next_seq == INT_MAX) break;
            unsigned char probe[PROBE_SIZE];
            write_u32(probe, WIRE_MAGIC);
            write_u32(probe + 4, next_seq);
            write_u64(probe + 8, now);
            write_u32(probe + 16, current_interval_ms);
            if (send(sd, probe, sizeof(probe), 0) != sizeof(probe)) {
                perror("send");
                close(sd);
                return 1;
            }

            pending[slot_idx].seq                 = next_seq;
            pending[slot_idx].send_ts_ns           = now;
            pending[slot_idx].interval_ms_at_send  = current_interval_ms;
            pending[slot_idx].state                = SLOT_PENDING;

            next_seq++;
            next_send_ns = now + (long long)current_interval_ms * 1000000LL;
        }

        while (receive_reply(sd, pending, next_seq, &most_recent_bitmap,
                             &most_recent_bitmap_seq) && !stop_requested) {}

        // ---- 3. Mark timed-out probes as LOST ----
        now = mono_ns();
        for (int i = 0; i < PENDING_SIZE; i++) {
            if (pending[i].state == SLOT_PENDING) {
                double age_ms = (now - pending[i].send_ts_ns) / 1e6;
                if (age_ms > TIMEOUT_MS) {
                    pending[i].state = SLOT_LOST;
                }
            }
        }

        // ---- 4. Emit resolved rows in strict sequence order ----
        while (1) {
            int slot_idx = next_to_log % PENDING_SIZE;
            SlotState st = pending[slot_idx].state;
            if (st == SLOT_EMPTY || st == SLOT_PENDING) break;
            if (pending[slot_idx].seq != next_to_log) {
                fprintf(stderr, "WARNING: seq mismatch in ring (expected %d, "
                                "found %d) -- skipping\n",
                                next_to_log, pending[slot_idx].seq);
                break;
            }
            emit_row(mode, next_to_log, t_start_ns, &pending[slot_idx],
                     &min_rtt, &consec_lost, &de, most_recent_bitmap, most_recent_bitmap_seq);
            pending[slot_idx].state = SLOT_EMPTY;
            pending[slot_idx].seq   = -1;
            next_to_log++;

            // ---- Stage 2: periodically re-evaluate sending rate ----
            if ((mode == MODE_FEEDBACK || mode == MODE_NAIVE) &&
                de.since_last_decision >= DECISION_INTERVAL) {
                de.since_last_decision = 0;
                char reason[160];
                int action = decision_engine_evaluate(&de, mode, reason, sizeof(reason));
                int old_interval = current_interval_ms;
                current_interval_ms = adjusted_interval(old_interval, action);
                if (current_interval_ms != old_interval) {
                    fprintf(stderr, "[decision @ seq=%d] %s -- interval %dms -> %dms\n",
                            next_to_log - 1, reason, old_interval, current_interval_ms);
                } else {
                    fprintf(stderr, "[decision @ seq=%d] %s -- interval unchanged (%dms)\n",
                            next_to_log - 1, reason, current_interval_ms);
                }
            }
        }

        // ---- 5. Sleep until next send time or until socket has data ----
        now = mono_ns();
        long long sleep_ns = next_send_ns - now;
        long long max_wait_ns = 20 * 1000000LL;
        if (sleep_ns > max_wait_ns) sleep_ns = max_wait_ns;
        if (sleep_ns < 0) sleep_ns = 0;

        fd_set rfds;
        FD_ZERO(&rfds);
        FD_SET(sd, &rfds);
        struct timeval tv;
        tv.tv_sec  = sleep_ns / 1000000000LL;
        tv.tv_usec = (sleep_ns % 1000000000LL) / 1000;
        select(sd + 1, &rfds, NULL, NULL, &tv);
    }

    while (receive_reply(sd, pending, next_seq, &most_recent_bitmap,
                         &most_recent_bitmap_seq)) {}
    for (int seq = next_to_log; seq < next_seq; seq++) {
        int slot_idx = seq % PENDING_SIZE;
        if (pending[slot_idx].seq == seq) {
            emit_row(mode, seq, t_start_ns, &pending[slot_idx], &min_rtt, &consec_lost,
                     &de, most_recent_bitmap, most_recent_bitmap_seq);
        }
    }

    close(sd);
    return 0;
}