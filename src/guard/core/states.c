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

static uint64_t deadline_after(uint64_t start, uint32_t wait)
{
    return start > UINT64_MAX - wait ? UINT64_MAX : start + wait;
}

static bool fresh(const struct sw_report *report, uint64_t now_ms)
{
    return report->h.size && report->h.time_ms <= now_ms &&
           now_ms - report->h.time_ms < SW_FRESH_MS &&
           report->posture != SW_UNKNOWN && report->confidence >= SW_MIN_CONFIDENCE;
}

static bool newer(const struct sw_header *capture, const struct sw_header *previous)
{
    if (!previous->size || capture->time_ms != previous->time_ms)
        return !previous->size || capture->time_ms > previous->time_ms;

    /* The camera count wraps. Order counts within one millisecond only. */
    const uint32_t advance = capture->seq - previous->seq;
    return advance != 0 && advance < (UINT32_C(1) << 31);
}

static void publish_state(struct sw_guard *guard, uint64_t now_ms)
{
    ++guard->state.h.seq;
    guard->state.h.time_ms = now_ms;
}

static void publish_alert(struct sw_guard *guard, enum sw_level level, uint64_t now_ms)
{
    if (guard->alert.level == level)
        return;
    ++guard->alert.h.seq;
    guard->alert.h.time_ms = now_ms;
    guard->alert.incident = guard->state.incident;
    guard->alert.level = level;
}

static bool apply(struct sw_guard *guard, enum sw_event event, enum sw_condition condition,
                  uint64_t now_ms)
{
    struct sw_state *state = &guard->state;
    const struct sw_transition *row = sw_find_transition(state->state, event, condition);
    if (!row)
        return false;

    state->state = row->to;
    switch (row->action) {
    case SW_START_QUIET: {
        /* Count silence from freshness expiry when the timer is late. */
        const uint64_t start = state->deadline_ms < now_ms ? state->deadline_ms : now_ms;
        state->deadline_ms = deadline_after(start, guard->waits.quiet_ms);
        break;
    }
    case SW_RESUME:
        state->deadline_ms = deadline_after(state->report.h.time_ms, SW_FRESH_MS);
        break;
    case SW_ASK:
        if (++guard->last_incident == 0)
            ++guard->last_incident;
        state->incident = guard->last_incident;
        state->deadline_ms = deadline_after(now_ms, guard->waits.answer_ms);
        break;
    case SW_SEND_FAMILY:
        state->deadline_ms = deadline_after(now_ms, guard->waits.family_ms);
        publish_alert(guard, SW_FAMILY, now_ms);
        break;
    case SW_SEND_CONTACT:
        state->deadline_ms = 0;
        publish_alert(guard, SW_CONTACT, now_ms);
        break;
    case SW_RESOLVE:
        state->incident = 0;
        publish_alert(guard, SW_NO_ALERT, now_ms);
        if (fresh(&state->report, now_ms)) {
            state->deadline_ms = deadline_after(state->report.h.time_ms, SW_FRESH_MS);
        } else {
            state->state = SW_UNCERTAIN;
            state->deadline_ms = deadline_after(now_ms, guard->waits.quiet_ms);
        }
        break;
    }
    publish_state(guard, now_ms);
    return true;
}

void sw_guard_init(struct sw_guard *guard, uint64_t now_ms)
{
    sw_guard_init_with_waits(guard, now_ms, &SW_DEFAULT_WAITS);
}

void sw_guard_init_with_waits(struct sw_guard *guard, uint64_t now_ms,
                              const struct sw_guard_waits *waits)
{
    *guard = (struct sw_guard){
        .state = {
            .h = {sizeof(guard->state), SW_STATE, SW_VERSION, 1, now_ms},
            .state = SW_UNCERTAIN,
            .deadline_ms = deadline_after(now_ms, waits->quiet_ms)
        },
        .alert = {
            .h = {sizeof(guard->alert), SW_ALERT, SW_VERSION, 1, now_ms},
            .level = SW_NO_ALERT
        },
        .waits = *waits
    };
}

void sw_guard_tick(struct sw_guard *guard, uint64_t now_ms)
{
    struct sw_state *state = &guard->state;
    if (state->state == SW_NORMAL && now_ms >= state->deadline_ms)
        apply(guard, SW_EV_LOSS, SW_IF_UNCERTAIN, now_ms);
    if (state->deadline_ms && now_ms >= state->deadline_ms)
        apply(guard, SW_EV_TIMEOUT, SW_IF_DUE, now_ms);
}

bool sw_guard_report(struct sw_guard *guard, const struct sw_report *report, uint64_t now_ms)
{
    sw_guard_tick(guard, now_ms);
    struct sw_state *state = &guard->state;
    if (report->h.time_ms > now_ms || now_ms - report->h.time_ms >= SW_FRESH_MS ||
        !newer(&report->h, &state->report.h))
        return false;

    state->report = *report;
    const bool confident = fresh(report, now_ms);
    const enum sw_event event = confident
        ? (report->fall ? SW_EV_FALL : SW_EV_OBSERVATION)
        : SW_EV_LOSS;
    if (!apply(guard, event, confident ? SW_IF_FRESH : SW_IF_UNCERTAIN, now_ms)) {
        if (state->state == SW_NORMAL)
            state->deadline_ms = deadline_after(report->h.time_ms, SW_FRESH_MS);
        publish_state(guard, now_ms);
    }
    return true;
}

bool sw_guard_answer(struct sw_guard *guard, const struct sw_answer *answer, uint64_t now_ms)
{
    sw_guard_tick(guard, now_ms);
    if (!guard->state.incident || answer->incident != guard->state.incident)
        return false;

    enum sw_event event;
    switch (answer->reply) {
    case SW_FINE: event = SW_EV_FINE; break;
    case SW_HELP: event = SW_EV_HELP; break;
    case SW_ACK:
        if (guard->alert.level == SW_CONTACT && guard->alert.h.time_ms == now_ms)
            return false;
        event = SW_EV_ACK;
        break;
    default:
        return false;
    }
    return apply(guard, event, SW_IF_OPEN_REPLY, now_ms);
}
