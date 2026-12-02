/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 */
#ifndef SW_CLOCK_H
#define SW_CLOCK_H
#include <stdint.h>
#include <stdlib.h>
#include <time.h>

static inline uint64_t sw_now_ms(void)
{
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) == -1)
        abort();
    return (uint64_t)now.tv_sec * 1000 + (uint64_t)now.tv_nsec / 1000000;
}
#endif
