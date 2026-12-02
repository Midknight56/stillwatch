/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 *
 * Stillwatch 0.1. Each local read or write transfers one complete record.
 * Integers are unsigned and little endian. The supported CPUs are little endian.
 * Zero all padding. Reject unsupported versions, types, lengths and field ranges.
 */
#ifndef SW_MSGS_H
#define SW_MSGS_H
#include <stdint.h>

#define SW_VERSION 1 /* Minor version. Major version is zero. */
#define SW_DEVICE "/dev/stillwatch"          /* write report or answer, read current state */
#define SW_ALERT_DEVICE "/dev/stillwatch-alert" /* read current alert, including NO_ALERT */
#define SW_FRAME_FIFO "/tmp/stillwatch/frame-ready" /* private camera to vision pipe */
#define SW_FRAME_SHM "/sw-frame"             /* POSIX shared memory, camera and vision only */
#define SW_FRAME_LOCK "/sw-frame-lock"       /* POSIX semaphore protecting header and JPEG */
#define SW_POINT_COUNT 33
#define SW_MISSING_POINT UINT16_MAX
#define SW_FRAME_CAPACITY (2u * 1024u * 1024u) /* JPEG bytes after the frame header */

enum sw_kind { SW_FRAME=1, SW_REPORT=2, SW_STATE=3, SW_ALERT=4, SW_ANSWER=5 };
enum sw_posture { SW_UNKNOWN=0, SW_STANDING=1, SW_SITTING=2, SW_LYING=3 };
enum sw_object { SW_NO_OBJECT=0, SW_CUP=1, SW_PHONE=2, SW_BOOK=3 };
enum sw_status { SW_NORMAL=0, SW_UNCERTAIN=1, SW_CHECKING=2, SW_ALERT_FAMILY=3,
                 SW_ALERT_CONTACT=4 }; /* UNCERTAIN is the guard state displayed as UNKNOWN */
enum sw_level { SW_NO_ALERT=0, SW_FAMILY=1, SW_CONTACT=2 };
enum sw_reply { SW_NONE=0, SW_FINE=1, SW_HELP=2, SW_ACK=3 }; /* family or contact sends ACK */

struct sw_header {
    uint16_t size;       /* whole record size in bytes */
    uint8_t kind;        /* sw_kind */
    uint8_t version;     /* SW_VERSION */
    uint32_t seq;        /* producer count from 1, modulo 2^32; report echoes camera count */
    uint64_t time_ms;    /* guest CLOCK_MONOTONIC ms, frame capture or event creation time */
};
struct sw_frame {
    struct sw_header h;  /* note in FIFO; identical header and fields lead the shared slot */
    uint32_t jpeg_bytes; /* 1..SW_FRAME_CAPACITY; zero only for the T0 note with no pixels */
    uint16_t width;      /* decoded pixel columns, zero in T0 */
    uint16_t height;     /* decoded pixel rows, zero in T0 */
};
struct sw_point {
    uint16_t x, y;       /* normalized 0..1000 from left/top, both 65535 for unseen */
};
struct sw_report {
    struct sw_header h;  /* preserve original capture time for freshness checks */
    uint8_t posture;     /* sw_posture */
    uint8_t fall;        /* 1 for a floor fall event, 0 otherwise */
    uint8_t object;      /* sw_object, zero for none or unrecognized */
    uint8_t confidence;  /* integer percent 0..100 */
    struct sw_point points[SW_POINT_COUNT]; /* MediaPipe Pose landmark order, indexes 0..32 */
};
struct sw_state {
    struct sw_header h;  /* seq counts state publications */
    uint64_t incident;   /* guard assigned nonzero identifier until resolved; 0 when idle */
    uint64_t deadline_ms;/* absolute monotonic deadline, zero if none */
    uint8_t state;       /* sw_status */
    uint8_t reserved[7]; /* zeros */
    struct sw_report report; /* latest accepted report; all zeros before the first one */
};
struct sw_alert {
    struct sw_header h;  /* same count and time on repeat reads of the same publication */
    uint64_t incident;   /* same incident as state, zero when idle */
    uint8_t level;       /* sw_level; deduplicate on (incident, level) */
    uint8_t reserved[7]; /* zeros */
};
struct sw_answer {
    struct sw_header h;  /* producer count and time the input was observed */
    uint64_t incident;   /* must equal the open incident */
    uint8_t reply;       /* sw_reply; NONE does not shorten the existing deadline */
    uint8_t reserved[7]; /* zeros */
};

_Static_assert(sizeof(struct sw_header)==16 && sizeof(struct sw_point)==4, "wire prefix");
_Static_assert(sizeof(struct sw_frame)==24 && sizeof(struct sw_report)==152, "vision records");
_Static_assert(sizeof(struct sw_state)==192 && sizeof(struct sw_alert)==32 &&
               sizeof(struct sw_answer)==32, "guard records");
#endif
