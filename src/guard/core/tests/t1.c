/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 */
#include <stdio.h>
#include <stdlib.h>
#include <stdbool.h>
#include "states.h"

#define CHECK(condition) do {                                               \
    if (!(condition)) {                                                     \
        fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #condition);          \
        exit(EXIT_FAILURE);                                                 \
    }                                                                      \
} while (0)

static bool report(struct sw_guard *guard, uint64_t now, uint64_t stamp,
                   uint32_t count, uint8_t posture, uint8_t confidence, bool fall)
{
    const struct sw_report record = {
        .h = {sizeof(record), SW_REPORT, SW_VERSION, count, stamp},
        .posture = posture, .confidence = confidence, .fall = fall
    };
    return sw_guard_report(guard, &record, now);
}

static bool pose(struct sw_guard *guard, uint64_t now, uint32_t count, bool fall)
{
    return report(guard, now, now, count, fall ? SW_LYING : SW_STANDING,
                  SW_MIN_CONFIDENCE, fall);
}

static bool reply(struct sw_guard *guard, uint64_t now, uint64_t incident,
                  enum sw_reply value)
{
    const struct sw_answer answer = {
        .h = {sizeof(answer), SW_ANSWER, SW_VERSION, 1, 0},
        .incident = incident, .reply = value
    };
    return sw_guard_answer(guard, &answer, now);
}

static void silence(void)
{
    struct sw_guard guard;
    const uint64_t start = 500;
    const uint64_t quiet = start + SW_QUIET_MS;
    sw_guard_init(&guard, start);
    sw_guard_tick(&guard, quiet - 1);
    CHECK(guard.state.state == SW_UNCERTAIN);
    sw_guard_tick(&guard, quiet);
    CHECK(guard.state.state == SW_CHECKING);
    CHECK(guard.state.h.time_ms == quiet);
    CHECK(guard.state.deadline_ms == quiet + SW_ANSWER_MS);
    CHECK(guard.state.incident != 0);
    CHECK(guard.alert.level == SW_NO_ALERT);

    sw_guard_init(&guard, start);
    CHECK(pose(&guard, quiet, 1, false));
    CHECK(guard.state.state == SW_CHECKING);

    sw_guard_init(&guard, start);
    CHECK(pose(&guard, start, 1, false));
    sw_guard_tick(&guard, start + SW_FRESH_MS + SW_QUIET_MS);
    CHECK(guard.state.state == SW_CHECKING);
    CHECK(guard.state.deadline_ms == start + SW_FRESH_MS + SW_QUIET_MS + SW_ANSWER_MS);
}

static void observations(void)
{
    struct sw_guard guard;
    const uint64_t capture = 500;
    const uint64_t expires = capture + SW_FRESH_MS;
    sw_guard_init(&guard, capture);
    CHECK(pose(&guard, capture + 100, 1, false));
    CHECK(guard.state.state == SW_NORMAL);
    CHECK(guard.state.deadline_ms == capture + 100 + SW_FRESH_MS);
    CHECK(report(&guard, capture + 101, capture + 100, 2, SW_STANDING, 60, false));
    CHECK(report(&guard, capture + 101, capture + 101, 3, SW_STANDING, 59, true));
    CHECK(guard.state.state == SW_UNCERTAIN);
    const uint64_t quiet = guard.state.deadline_ms;
    CHECK(quiet == capture + 101 + SW_QUIET_MS);
    CHECK(report(&guard, capture + 102, capture + 102, 4, SW_UNKNOWN, 100, true));
    CHECK(guard.state.deadline_ms == quiet);
    CHECK(pose(&guard, capture + 103, 5, false));
    CHECK(guard.state.state == SW_NORMAL);
    CHECK(pose(&guard, capture + 104, 6, true));
    CHECK(guard.state.state == SW_CHECKING);

    sw_guard_init(&guard, capture);
    CHECK(pose(&guard, capture, 1, false));
    CHECK(!report(&guard, capture, capture + 1, 2, SW_LYING, 100, true));
    CHECK(!report(&guard, capture + 1, capture, 1, SW_LYING, 100, true));
    CHECK(!report(&guard, capture + 1, capture, 0, SW_LYING, 100, true));
    CHECK(!report(&guard, capture + 1, capture - 1, 9, SW_LYING, 100, true));
    CHECK(guard.state.report.h.seq == 1);
    CHECK(guard.state.state == SW_NORMAL);
    sw_guard_tick(&guard, expires - 1);
    CHECK(guard.state.state == SW_NORMAL);
    CHECK(!report(&guard, expires, capture, 2, SW_LYING, 100, true));
    CHECK(guard.state.state == SW_UNCERTAIN);
    CHECK(guard.state.deadline_ms == expires + SW_QUIET_MS);

    sw_guard_init(&guard, capture);
    CHECK(pose(&guard, capture, UINT32_MAX, false));
    CHECK(pose(&guard, capture, 0, false));
    CHECK(!pose(&guard, capture, UINT32_MAX, true));
    CHECK(guard.state.report.h.seq == 0);
}

static uint64_t fall(struct sw_guard *guard, uint64_t now)
{
    sw_guard_init(guard, now);
    CHECK(pose(guard, now, 1, true));
    CHECK(guard->state.state == SW_CHECKING);
    CHECK(guard->state.incident != 0);
    return guard->state.incident;
}

static void answer_window(void)
{
    const uint64_t now = 500;
    const uint64_t due = now + SW_ANSWER_MS;
    for (uint64_t arrival = due - 1; arrival <= due + 1; ++arrival) {
        struct sw_guard guard;
        for (enum sw_reply value = SW_FINE; value <= SW_HELP; ++value) {
            const uint64_t incident = fall(&guard, now);
            CHECK(!reply(&guard, now + 1, incident, SW_NONE));
            CHECK(!reply(&guard, now + 1, incident + 1, value));
            CHECK(!reply(&guard, now + 1, incident, SW_ACK));
            CHECK(pose(&guard, due - 2, 2, true));
            CHECK(guard.state.incident == incident);
            CHECK(guard.state.deadline_ms == due);
            CHECK(reply(&guard, arrival, incident, value) == (arrival < due));
            if (value == SW_FINE && arrival < due) {
                CHECK(guard.state.state == SW_NORMAL);
                CHECK(guard.state.incident == 0);
                CHECK(guard.alert.level == SW_NO_ALERT);
            } else {
                CHECK(guard.state.state == SW_ALERT_FAMILY);
                CHECK(guard.state.deadline_ms == arrival + SW_FAMILY_MS);
                CHECK(guard.alert.level == SW_FAMILY);
                CHECK(guard.alert.incident == incident);
                CHECK(guard.alert.h.time_ms == arrival);
            }
        }
    }
}

static void family_window(void)
{
    const uint64_t now = 500;
    const uint64_t due = now + 1 + SW_FAMILY_MS;
    for (uint64_t arrival = due - 1; arrival <= due + 1; ++arrival) {
        struct sw_guard guard;
        const uint64_t incident = fall(&guard, now);
        CHECK(reply(&guard, now + 1, incident, SW_HELP));
        CHECK(!reply(&guard, now + 2, incident + 1, SW_ACK));
        CHECK(!reply(&guard, now + 2, incident, SW_FINE));
        CHECK(pose(&guard, due - 2, 2, false));
        sw_guard_tick(&guard, due - 1);
        CHECK(guard.alert.level == SW_FAMILY);
        CHECK(guard.alert.h.seq == 2);
        CHECK(reply(&guard, arrival, incident, SW_ACK) == (arrival < due));
        if (arrival >= due) {
            CHECK(guard.state.state == SW_ALERT_CONTACT);
            CHECK(guard.state.deadline_ms == 0);
            CHECK(guard.alert.level == SW_CONTACT);
            CHECK(guard.alert.incident == incident);
            CHECK(guard.alert.h.seq == 3);
            CHECK(!reply(&guard, arrival + 1, incident + 1, SW_ACK));
            CHECK(reply(&guard, arrival + 1, incident, SW_ACK));
        }
        CHECK(guard.state.state == SW_NORMAL);
        CHECK(guard.state.incident == 0);
        CHECK(guard.alert.level == SW_NO_ALERT);
        CHECK(guard.alert.incident == 0);
    }

    struct sw_guard guard;
    const uint64_t incident = fall(&guard, now);
    CHECK(reply(&guard, now + 1, incident, SW_HELP));
    sw_guard_tick(&guard, due);
    CHECK(!reply(&guard, due, incident, SW_ACK));
    CHECK(guard.alert.level == SW_CONTACT);
    CHECK(reply(&guard, due + 1, incident, SW_ACK));
    CHECK(guard.state.state == SW_UNCERTAIN);
    CHECK(guard.state.deadline_ms == due + 1 + SW_QUIET_MS);
}

static void stale_resolution(void)
{
    struct sw_guard guard;
    const uint64_t now = 500;
    const uint64_t resolved = now + SW_FRESH_MS;
    const uint64_t incident = fall(&guard, now);
    CHECK(reply(&guard, resolved, incident, SW_FINE));
    CHECK(guard.state.state == SW_UNCERTAIN);
    CHECK(guard.state.incident == 0);
    CHECK(guard.state.deadline_ms == resolved + SW_QUIET_MS);
    CHECK(!report(&guard, resolved + 1, now, 1, SW_STANDING, 100, false));
    sw_guard_tick(&guard, resolved + SW_QUIET_MS - 1);
    CHECK(guard.state.state == SW_UNCERTAIN);
    sw_guard_tick(&guard, resolved + SW_QUIET_MS);
    CHECK(guard.state.state == SW_CHECKING);
    CHECK(guard.state.incident > incident);
    CHECK(!reply(&guard, resolved + SW_QUIET_MS, incident, SW_FINE));
}

static void supplied_waits(void)
{
    struct sw_guard guard;
    const struct sw_guard_waits waits = {.quiet_ms = 6000, .answer_ms = 5000,
                                         .family_ms = 7000};
    const uint64_t start = 100;
    sw_guard_init_with_waits(&guard, start, &waits);
    sw_guard_tick(&guard, start + 5999);
    CHECK(guard.state.state == SW_UNCERTAIN);
    sw_guard_tick(&guard, start + 6000);
    CHECK(guard.state.state == SW_CHECKING);
    sw_guard_tick(&guard, start + 10999);
    CHECK(guard.state.state == SW_CHECKING);
    sw_guard_tick(&guard, start + 11000);
    CHECK(guard.alert.level == SW_FAMILY);
    sw_guard_tick(&guard, start + 17999);
    CHECK(guard.alert.level == SW_FAMILY);
    sw_guard_tick(&guard, start + 18000);
    CHECK(guard.alert.level == SW_CONTACT);
}

int main(void)
{
    silence();
    puts("PASS silence and quiet deadline");
    observations();
    puts("PASS observations, freshness and replay");
    answer_window();
    puts("PASS answer deadline, NONE and incident checks");
    family_window();
    puts("PASS family deadline and both alert acknowledgements");
    stale_resolution();
    puts("PASS new quiet window after stale resolution");
    supplied_waits();
    puts("PASS supplied quiet, answer and family waits");
    return EXIT_SUCCESS;
}
