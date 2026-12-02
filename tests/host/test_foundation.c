/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 */
#include <stdio.h>
#include "states.h"

static int fall_has_a_question(void)
{
    const struct sw_transition *row = sw_find_transition(SW_NORMAL, SW_EV_FALL, SW_IF_FRESH);
    return row && row->to == SW_CHECKING && row->action == SW_ASK;
}

static int open_alert_ignores_fall(void)
{
    return !sw_find_transition(SW_ALERT_FAMILY, SW_EV_FALL, SW_IF_FRESH);
}

int main(void)
{
    const struct { const char *name; int (*run)(void); } tests[] = {
        {"fresh fall opens a check", fall_has_a_question},
        {"open alert ignores another fall", open_alert_ignores_fall}
    };
    int failures = 0;
    for (size_t i = 0; i < sizeof(tests) / sizeof(tests[0]); ++i) {
        int passed = tests[i].run();
        printf("%s %s\n", passed ? "PASS" : "FAIL", tests[i].name);
        failures += !passed;
    }
    return failures != 0;
}
