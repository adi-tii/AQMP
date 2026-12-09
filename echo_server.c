#include <arpa/inet.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#include "protocol.h"

#define MAX_CLIENTS 8
#define IDLE_NS INT64_C(30000000000)
#define INVALID_GAP UINT64_MAX

typedef struct {
    struct in_addr address;
    in_port_t port;
    int anchor;
    uint32_t bitmap;
    uint64_t last_activity;
    uint64_t last_arrival;
    uint64_t last_send;
} ClientState;

static ClientState clients[MAX_CLIENTS];

static uint64_t monotonic_ns(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (uint64_t)now.tv_sec * UINT64_C(1000000000) + now.tv_nsec;
}

static ClientState *client_for(struct sockaddr_in peer, uint64_t now) {
    ClientState *available = NULL;
    for (size_t i = 0; i < MAX_CLIENTS; i++) {
        ClientState *client = &clients[i];
        if (!client->last_activity || now - client->last_activity >= IDLE_NS) {
            if (!available) available = client;
        } else if (client->address.s_addr == peer.sin_addr.s_addr &&
                   client->port == peer.sin_port) {
            return client;
        }
    }
    if (available) {
        *available = (ClientState){.address = peer.sin_addr, .port = peer.sin_port,
                                   .anchor = -1};
    }
    return available;
}

static uint64_t record_arrival(ClientState *client, int seq, uint64_t sent,
                               uint64_t now) {
    uint64_t encoded_gap = INVALID_GAP;
    if (seq > client->anchor) {
        if (client->anchor >= 0 && sent > client->last_send) {
            double gap_us = ((double)(now - client->last_arrival) -
                             (double)(sent - client->last_send)) / 1000.0;
            if (gap_us >= -1000000000.0 && gap_us <= 1000000000.0) {
                encoded_gap = (uint64_t)(gap_us + 1000000000.0);
            }
        }
        client->last_arrival = now;
        client->last_send = sent;
    }
    merge_receipts(&client->bitmap, &client->anchor, 1u, seq);
    client->last_activity = now;
    return encoded_gap;
}

int main(void) {
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0) {
        perror("socket");
        return 1;
    }
    struct sockaddr_in local = {.sin_family = AF_INET, .sin_port = htons(PORT)};
    if (bind(fd, (struct sockaddr *)&local, sizeof(local)) < 0) {
        perror("bind");
        close(fd);
        return 1;
    }
    fprintf(stderr, "AQMP reflector listening on UDP port %d\n", PORT);
    puts("wall_time,seq,from_ip,from_port,current_interval_ms,bitmap_anchor,recv_bitmap_hex,reply_sent");
    fflush(stdout);

    for (;;) {
        unsigned char probe[PROBE_SIZE + 1];
        struct sockaddr_in peer = {0};
        socklen_t peer_length = sizeof(peer);
        ssize_t size = recvfrom(fd, probe, sizeof(probe), 0,
                                (struct sockaddr *)&peer, &peer_length);
        if (size < 0) {
            if (errno == EINTR) continue;
            perror("recvfrom");
            close(fd);
            return 1;
        }
        if (size != PROBE_SIZE || read_u32(probe) != WIRE_MAGIC) continue;
        uint32_t seq = read_u32(probe + 4);
        if (seq >= INT_MAX) continue;

        uint64_t now = monotonic_ns();
        ClientState *client = client_for(peer, now);
        if (!client) {
            fprintf(stderr, "Client table full, dropping sequence %u\n", seq);
            continue;
        }
        uint64_t sent = read_u64(probe + 8);
        uint64_t gap = record_arrival(client, (int)seq, sent, now);

        unsigned char ack[ACK_SIZE];
        write_u32(ack, WIRE_MAGIC);
        write_u32(ack + 4, seq);
        write_u32(ack + 8, client->anchor);
        write_u32(ack + 12, client->bitmap);
        write_u64(ack + 16, gap);
        write_u32(ack + 24, (uint32_t)sent);

        int reply_sent = sendto(fd, ack, sizeof(ack), 0,
                                (struct sockaddr *)&peer, peer_length) == sizeof(ack);
        if (!reply_sent) perror("sendto");
        struct timeval wall;
        gettimeofday(&wall, NULL);
        printf("%ld.%06ld,%u,%s,%u,%u,%d,%08x,%d\n", (long)wall.tv_sec,
               (long)wall.tv_usec, seq, inet_ntoa(peer.sin_addr), ntohs(peer.sin_port),
               read_u32(probe + 16), client->anchor, client->bitmap, reply_sent);
        fflush(stdout);
    }
}
