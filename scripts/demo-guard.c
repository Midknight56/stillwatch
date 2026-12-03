/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 * Bind the portable guard to the local fixture.
 */
#include "states.h"

static struct sw_guard guard;

void demo_init(uint64_t now)
{
    const struct sw_guard_waits waits = {90000, 5000, 7000};
    sw_guard_init_with_waits(&guard, now, &waits);
}

void demo_tick(uint64_t now)
{
    sw_guard_tick(&guard, now);
}

void demo_report(const struct sw_report *report, uint64_t now)
{
    sw_guard_report(&guard, report, now);
}

void demo_fine(uint64_t incident, uint64_t now)
{
    const struct sw_answer answer = {
        .h = {sizeof(answer), SW_ANSWER, SW_VERSION, 1, now},
        .incident = incident,
        .reply = SW_FINE
    };
    sw_guard_answer(&guard, &answer, now);
}

void demo_state(struct sw_state *state)
{
    *state = guard.state;
}

void demo_alert(struct sw_alert *alert)
{
    *alert = guard.alert;
}
