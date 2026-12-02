/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 * Guard contract. No platform calls. The caller supplies monotonic milliseconds.
 */
#ifndef SW_STATES_H
#define SW_STATES_H
#include <stdbool.h>
#include "sw_msgs.h"

enum sw_wait_ms { SW_FRESH_MS=2000, SW_QUIET_MS=10000, SW_ANSWER_MS=15000,
                  SW_FAMILY_MS=60000 };
#define SW_MIN_CONFIDENCE 60 /* below this percent, treat the observation as unknown */

enum sw_event { SW_EV_OBSERVATION, SW_EV_FALL, SW_EV_LOSS, SW_EV_TIMEOUT,
                SW_EV_FINE, SW_EV_HELP, SW_EV_ACK };
enum sw_condition { SW_IF_FRESH, SW_IF_UNCERTAIN, SW_IF_DUE, SW_IF_OPEN_REPLY };
enum sw_action { SW_START_QUIET, SW_RESUME, SW_ASK, SW_SEND_FAMILY, SW_SEND_CONTACT,
                 SW_RESOLVE };
struct sw_transition {
    enum sw_status from;
    enum sw_event event;
    enum sw_condition condition;
    enum sw_status to;
    enum sw_action action;
};

/* Start in UNKNOWN with a quiet deadline. Timeouts win ties. Ignore unmatched
 * events, including NONE and repeated reports while checking. Fresh means a
 * newer capture, age < SW_FRESH_MS, known posture and sufficient confidence.
 * Loss means an expired observation, or a newer unsure report. Replays never
 * renew freshness. A reply must match the incident; use guard arrival time.
 * Fine/help apply only before the answer deadline. ACK resolves an active alert.
 */
static const struct sw_transition sw_transitions[] = {
    {SW_NORMAL, SW_EV_LOSS, SW_IF_UNCERTAIN, SW_UNCERTAIN, SW_START_QUIET},
    {SW_NORMAL, SW_EV_FALL, SW_IF_FRESH, SW_CHECKING, SW_ASK},
    {SW_UNCERTAIN, SW_EV_OBSERVATION, SW_IF_FRESH, SW_NORMAL, SW_RESUME},
    {SW_UNCERTAIN, SW_EV_FALL, SW_IF_FRESH, SW_CHECKING, SW_ASK},
    {SW_UNCERTAIN, SW_EV_TIMEOUT, SW_IF_DUE, SW_CHECKING, SW_ASK},
    {SW_CHECKING, SW_EV_FINE, SW_IF_OPEN_REPLY, SW_NORMAL, SW_RESOLVE},
    {SW_CHECKING, SW_EV_HELP, SW_IF_OPEN_REPLY, SW_ALERT_FAMILY, SW_SEND_FAMILY},
    {SW_CHECKING, SW_EV_TIMEOUT, SW_IF_DUE, SW_ALERT_FAMILY, SW_SEND_FAMILY},
    {SW_ALERT_FAMILY, SW_EV_ACK, SW_IF_OPEN_REPLY, SW_NORMAL, SW_RESOLVE},
    {SW_ALERT_FAMILY, SW_EV_TIMEOUT, SW_IF_DUE, SW_ALERT_CONTACT, SW_SEND_CONTACT},
    {SW_ALERT_CONTACT, SW_EV_ACK, SW_IF_OPEN_REPLY, SW_NORMAL, SW_RESOLVE}
};
#define SW_TRANSITION_COUNT (sizeof(sw_transitions) / sizeof(sw_transitions[0]))
/* Returns the matching row, or NULL when the event leaves the current state alone. */
const struct sw_transition *sw_find_transition(enum sw_status state, enum sw_event event,
                                               enum sw_condition condition);

struct sw_guard_waits {
    uint32_t quiet_ms, answer_ms, family_ms;
};

#define SW_DEFAULT_WAITS ((struct sw_guard_waits){SW_QUIET_MS, SW_ANSWER_MS, SW_FAMILY_MS})

struct sw_guard {
    struct sw_state state;
    struct sw_alert alert;
    uint64_t last_incident; /* Restore with the snapshots to keep incident numbers unique. */
    struct sw_guard_waits waits;
};

/* One caller supplies nondecreasing monotonic time. Schedule the next tick
 * from state.deadline_ms. It is the freshness deadline in NORMAL and zero
 * when no timer is needed. Late ticks leave a full window for new replies.
 *
 * The caller validates message formats. Each input processes due timers first.
 * A report returns true when saved, even during an incident. Reports never
 * change an active incident. An answer returns true when it changes the phase.
 * An ACK at the instant contact is published leaves the contact alert open.
 */
void sw_guard_init(struct sw_guard *guard, uint64_t now_ms);
void sw_guard_init_with_waits(struct sw_guard *guard, uint64_t now_ms,
                              const struct sw_guard_waits *waits);
void sw_guard_tick(struct sw_guard *guard, uint64_t now_ms);
bool sw_guard_report(struct sw_guard *guard, const struct sw_report *report, uint64_t now_ms);
bool sw_guard_answer(struct sw_guard *guard, const struct sw_answer *answer, uint64_t now_ms);
#endif
