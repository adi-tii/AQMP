#include <assert.h>
#define main monitor_entry_point
#include "../monitor.c"
#undef main

typedef enum { CLEAN, FORWARD_DROP, REPLY_DROP, MIXED, BLACKOUT, REVERSE_QUEUE } Scenario;

static void test_receipts(void) {
    unsigned char bytes[8];
    write_u64(bytes, UINT64_C(0x0102030405060708));
    assert(bytes[0] == 1 && bytes[7] == 8);
    assert(read_u64(bytes) == UINT64_C(0x0102030405060708));

    uint32_t bitmap = 0;
    int anchor = -1;
    merge_receipts(&bitmap, &anchor, 1u, 0);
    merge_receipts(&bitmap, &anchor, 1u, 2);
    assert(anchor == 2 && bitmap == 5u);
    merge_receipts(&bitmap, &anchor, 1u, 1);
    merge_receipts(&bitmap, &anchor, 1u, 1);
    assert(anchor == 2 && bitmap == 7u);
    merge_receipts(&bitmap, &anchor, 1u, 34);
    merge_receipts(&bitmap, &anchor, 7u, 2);
    assert(anchor == 34 && bitmap == 1u);
    assert(!bitmap_confirms_seq(bitmap, anchor, 2));
}

typedef struct {
    int sent;
    int delivered;
    int replies;
    int receipt_confirmed;
    int unknown;
    int backoffs;
    int interval;
    int replies_generated;
    int reverse_queue_drops;
    int max_reverse_wait_ms;
} Result;

// Drop masks are fixed by sequence number. The FIFO case also delays replies.
// Timeouts use only feedback delivered by the modeled decision time.
static Result replay(Scenario scenario, SenderMode mode) {
    enum { DURATION_MS = 60000, LIMIT = DURATION_MS / INTERVAL_MS + 1 };
    int expiry[LIMIT];
    int replied[LIMIT] = {0};
    int reply_at[LIMIT];
    int reply_anchor[LIMIT];
    uint32_t receipt_snapshot[LIMIT];
    int reverse_free_at = 0;
    int next_reply = 0;
    int next = 0;
    int next_to_resolve = 0;
    int send_at = 0;
    int server_anchor = -1, sender_anchor = -1;
    uint32_t server_bitmap = 0, sender_bitmap = 0;
    DecisionEngine engine;
    decision_engine_init(&engine);
    Result result = {.interval = INTERVAL_MS};

    for (int now = 0; now < DURATION_MS + TIMEOUT_MS; now++) {
        // Background datagrams share a FIFO with feedback in this model.
        if (scenario == REVERSE_QUEUE && now < DURATION_MS && now % 180 == 0) {
            if (reverse_free_at < now) reverse_free_at = now;
            if (reverse_free_at - now < 360) reverse_free_at += 120;
        }
        if (now == send_at && now < DURATION_MS) {
            int seq = next++;
            int forward_drop = (scenario == FORWARD_DROP || scenario == MIXED) && seq % 5 == 0;
            int reply_drop = (scenario == REPLY_DROP && seq % 4 == 0) ||
                             (scenario == MIXED && seq % 4 == 1) ||
                             (scenario == BLACKOUT && seq >= 40 && seq < 80);
            expiry[seq] = now + TIMEOUT_MS;
            reply_at[seq] = -1;
            result.sent++;
            if (!forward_drop) {
                result.delivered++;
                result.replies_generated++;
                merge_receipts(&server_bitmap, &server_anchor, 1u, seq);
            }
            if (!forward_drop && !reply_drop) {
                int wait = 0;
                if (scenario == REVERSE_QUEUE) {
                    if (reverse_free_at < now) reverse_free_at = now;
                    wait = reverse_free_at - now;
                    if (wait >= 360) result.reverse_queue_drops++;
                    else reverse_free_at += 120;
                }
                if (wait < 360) {
                    if (wait > result.max_reverse_wait_ms) result.max_reverse_wait_ms = wait;
                    reply_at[seq] = scenario == REVERSE_QUEUE ? reverse_free_at : now;
                    receipt_snapshot[seq] = server_bitmap;
                    reply_anchor[seq] = server_anchor;
                }
            }
        }

        while (next_reply < next && reply_at[next_reply] <= now) {
            int seq = next_reply++;
            if (reply_at[seq] < 0) continue;
            merge_receipts(&sender_bitmap, &sender_anchor, receipt_snapshot[seq], reply_anchor[seq]);
            if (now <= expiry[seq]) {
                replied[seq] = 1;
                result.replies++;
            }
        }
        while (next_to_resolve < next) {
            int seq = next_to_resolve;
            if (!replied[seq] && now < expiry[seq]) break;
            Outcome outcome = OUTCOME_MATCHED;
            if (!replied[seq]) {
                if (bitmap_confirms_seq(sender_bitmap, sender_anchor, seq)) {
                    outcome = OUTCOME_DOWNLINK_LOST;
                    result.receipt_confirmed++;
                } else {
                    outcome = OUTCOME_UNKNOWN;
                    result.unknown++;
                }
            }
            next_to_resolve++;
            decision_engine_record(&engine, seq, outcome, 0);
            if (mode != MODE_BASELINE && engine.since_last_decision >= DECISION_INTERVAL) {
                engine.since_last_decision = 0;
                char reason[160];
                int action = decision_engine_evaluate(&engine, mode, reason, sizeof(reason));
                int interval = adjusted_interval(result.interval, action);
                result.backoffs += interval > result.interval;
                result.interval = interval;
            }
        }
        if (now == send_at) send_at = now + result.interval;
    }
    assert(next == next_to_resolve);
    assert(result.sent == result.replies + result.receipt_confirmed + result.unknown);
    return result;
}

int main(void) {
    test_receipts();
    const char *scenarios[] = {"clean", "forward_drop", "reply_drop", "mixed", "blackout", "reverse_queue"};
    const char *modes[] = {"baseline", "feedback", "naive"};
    puts("scenario,mode,sent,forward_delivered,timely_replies,confirmed_receipt_timeouts,"
         "unknown_timeouts,backoffs,final_interval_ms,replies_generated,"
         "reverse_queue_drops,max_reverse_wait_ms");
    for (Scenario scenario = CLEAN; scenario <= REVERSE_QUEUE; scenario++) {
        for (SenderMode mode = MODE_BASELINE; mode <= MODE_NAIVE; mode++) {
            Result result = replay(scenario, mode);
            if (scenario == CLEAN) assert(result.sent == 240 && result.backoffs == 0);
            if (scenario == REPLY_DROP && mode == MODE_FEEDBACK) {
                assert(result.sent == 240 && result.receipt_confirmed == 60 && result.unknown == 0);
            }
            if ((scenario == FORWARD_DROP || scenario == BLACKOUT) && mode == MODE_FEEDBACK) {
                assert(result.backoffs > 0 && result.unknown > 0);
            }
            if (scenario == REPLY_DROP && mode == MODE_NAIVE) assert(result.backoffs > 0);
            printf("%s,%s,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d\n", scenarios[scenario], modes[mode],
                   result.sent, result.delivered, result.replies, result.receipt_confirmed,
                   result.unknown, result.backoffs, result.interval, result.replies_generated,
                   result.reverse_queue_drops, result.max_reverse_wait_ms);
        }
    }
}
