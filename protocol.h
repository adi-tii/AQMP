#ifndef AQMP_PROTOCOL_H
#define AQMP_PROTOCOL_H

#include <stdint.h>

#define PORT 9003
#define PROBE_SIZE 20
#define ACK_SIZE 28
#define WIRE_MAGIC UINT32_C(0x41514d32)
#define BITMAP_WIDTH 32

static inline uint32_t read_u32(const unsigned char *bytes) {
    return ((uint32_t)bytes[0] << 24) | ((uint32_t)bytes[1] << 16) |
           ((uint32_t)bytes[2] << 8) | bytes[3];
}

static inline void write_u32(unsigned char *bytes, uint32_t value) {
    bytes[0] = value >> 24;
    bytes[1] = value >> 16;
    bytes[2] = value >> 8;
    bytes[3] = value;
}

static inline uint64_t read_u64(const unsigned char *bytes) {
    return ((uint64_t)read_u32(bytes) << 32) | read_u32(bytes + 4);
}

static inline void write_u64(unsigned char *bytes, uint64_t value) {
    write_u32(bytes, value >> 32);
    write_u32(bytes + 4, value);
}

static inline void merge_receipts(uint32_t *bitmap, int *anchor,
                                  uint32_t received, int received_anchor) {
    if (received_anchor > *anchor) {
        int shift = received_anchor - *anchor;
        *bitmap = shift < BITMAP_WIDTH ? *bitmap << shift : 0;
        *anchor = received_anchor;
    }
    int shift = *anchor - received_anchor;
    if (shift < BITMAP_WIDTH) *bitmap |= received << shift;
}

#endif
