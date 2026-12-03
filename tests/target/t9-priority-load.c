/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 */
#include <errno.h>
#include <inttypes.h>
#include <poll.h>
#include <sched.h>
#include <stdio.h>
#include <string.h>
#include <sys/neutrino.h>
#include <unistd.h>
#include "clock.h"

static int priority(int value)
{
    struct sched_param param = {.sched_priority = value};
    return sched_setscheduler(0, SCHED_RR, &param);
}

static int pin_to_cpu(int cpu)
{
    /* The test boots exactly two virtual CPUs, so one word holds each mask. */
    struct {
        int size;
        unsigned runmask, inherit;
    } masks = {1, 1U << cpu, 1U << cpu};
    return ThreadCtl(_NTO_TCTL_RUNMASK_GET_AND_SET_INHERIT, &masks);
}

static int wait_until(uint64_t time)
{
    struct timespec wake = {.tv_sec = time / 1000, .tv_nsec = time % 1000 * 1000000};
    int error;
    do {
        error = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &wake, NULL);
    } while (error == EINTR);
    if (error) {
        errno = error;
        perror("wait for workload start");
        return -1;
    }
    return 0;
}

static uint64_t spin_until(uint64_t end)
{
    uint64_t now;
    do {
        now = sw_now_ms();
    } while (now < end);
    return now;
}

static int work(void)
{
    uint64_t now = sw_now_ms();
    printf("%" PRIu64 "\n", now);
    if (fflush(stdout) == EOF)
        return 1;

    /* Give the low priority guard short gaps to take the fall. */
    struct pollfd input = {.fd = STDIN_FILENO, .events = POLLIN};
    for (;;) {
        spin_until(sw_now_ms() + 20);
        int ready = poll(&input, 1, 20);
        if (ready > 0)
            break;
        if (ready < 0 && errno != EINTR) {
            perror("wait for answer deadline");
            return 1;
        }
    }

    uint64_t deadline;
    if (scanf("%" SCNu64, &deadline) != 1 || deadline < 1200) {
        fputs("missing answer deadline\n", stderr);
        return 1;
    }
    uint64_t start = deadline - 1200;
    uint64_t end = deadline + 1200;
    now = sw_now_ms();
    while (now + 40 < start) {
        now = spin_until(now + 20);
        if (wait_until(now + 20) < 0)
            return 1;
        now = sw_now_ms();
    }
    if (wait_until(start) < 0)
        return 1;
    uint64_t began = sw_now_ms();
    now = spin_until(end);
    printf("%" PRIu64 " %" PRIu64 "\n", began, now);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 3 && !strcmp(argv[1], "probe")) {
        struct sched_param param;
        int policy = SchedGet(atoi(argv[2]), 1, &param);
        if (policy < 0) {
            perror("read guard priority");
            return 1;
        }
        printf("%s %d\n", policy == SCHED_RR ? "RR" : "other", param.sched_priority);
        return 0;
    }
    if (argc == 2 && !strcmp(argv[1], "busy")) {
        if (pin_to_cpu(1) < 0 || priority(16) < 0) {
            perror("prepare test workload");
            return 1;
        }
        return work();
    }
    if (argc >= 5 && !strcmp(argv[1], "run")) {
        if (pin_to_cpu(atoi(argv[2])) < 0 || priority(atoi(argv[3])) < 0) {
            perror("prepare test process");
            return 1;
        }
        execvp(argv[4], &argv[4]);
        perror("start test process");
        return 1;
    }
    return 2;
}
