/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 */
#include <stddef.h>
#include "states.h"

const struct sw_transition *sw_find_transition(enum sw_status state, enum sw_event event,
                                               enum sw_condition condition)
{
    for (size_t i = 0; i < SW_TRANSITION_COUNT; ++i) {
        const struct sw_transition *row = &sw_transitions[i];
        if (row->from == state && row->event == event && row->condition == condition)
            return row;
    }
    return NULL;
}
