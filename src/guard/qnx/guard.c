/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 * T0 resource manager. One dispatch thread owns the snapshots and timer.
 */
#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/dispatch.h>
#include <sys/iofunc.h>
#include <sys/neutrino.h>
#include "clock.h"
#include "states.h"

static iofunc_attr_t control, alerts;
static struct sw_state state = {.h = {sizeof(state), SW_STATE, SW_VERSION, 1, 0},
                                .state = SW_UNCERTAIN};
static struct sw_alert alert = {.h = {sizeof(alert), SW_ALERT, SW_VERSION, 1, 0}};
static timer_t timer;
static FILE *journal;

static void publish(enum sw_status next, uint64_t now)
{
    state.state = next;
    state.h.time_ms = now;
    ++state.h.seq;
    static const char *names[] = {"NORMAL", "UNKNOWN", "CHECKING", "ALERT_FAMILY", "ALERT_CONTACT"};
    fprintf(journal, "state %" PRIu64 " %s\n", state.incident, names[next]);
    fflush(journal);
}

static void check_deadline(uint64_t now)
{
    if (state.state != SW_CHECKING || now < state.deadline_ms)
        return;
    state.deadline_ms = 0; /* T0 ends at family notification. */
    publish(SW_ALERT_FAMILY, now);
    ++alert.h.seq;
    alert.h.time_ms = now;
    alert.incident = state.incident;
    alert.level = SW_FAMILY;
}

static int on_timer(message_context_t *ctp, int code, unsigned flags, void *handle)
{
    (void)ctp; (void)code; (void)flags; (void)handle;
    check_deadline(sw_now_ms());
    return 0;
}

static int read_snapshot(resmgr_context_t *ctp, io_read_t *msg, void *handle)
{
    iofunc_ocb_t *ocb = handle;
    int status = iofunc_read_verify(ctp, msg, ocb, NULL);
    if (status != EOK) return status;
    if (msg->i.xtype != _IO_XTYPE_NONE) return ENOSYS;
    size_t size = ocb->attr == &alerts ? sizeof(alert) : sizeof(state);
    if (!msg->i.nbytes) return EOK;
    if ((size_t)msg->i.nbytes < size) return EMSGSIZE;
    _IO_SET_READ_NBYTES(ctp, size);
    return _RESMGR_PTR(ctp, ocb->attr == &alerts ? (void *)&alert : (void *)&state, size);
}

static int valid_points(const struct sw_report *r)
{
    for (int i = 0; i < SW_POINT_COUNT; ++i) {
        const struct sw_point p = r->points[i];
        if ((p.x > 1000 || p.y > 1000) &&
            !(p.x == SW_MISSING_POINT && p.y == SW_MISSING_POINT)) return 0;
    }
    return 1;
}

static int write_report(resmgr_context_t *ctp, io_write_t *msg, void *handle)
{
    iofunc_ocb_t *ocb = handle;
    struct sw_report r;
    int status = iofunc_write_verify(ctp, msg, ocb, NULL);
    if (status != EOK) return status;
    if (ocb->attr != &control) return EACCES;
    if (msg->i.xtype != _IO_XTYPE_NONE) return ENOSYS;
    if (msg->i.nbytes != sizeof(r)) return EMSGSIZE;
    if (resmgr_msgread(ctp, &r, sizeof(r), sizeof(msg->i)) != sizeof(r)) return EBADMSG;
    if (r.h.size != sizeof(r) || r.h.kind != SW_REPORT || r.h.version != SW_VERSION ||
        r.posture > SW_LYING || r.fall > 1 || r.object > SW_BOOK ||
        r.confidence > 100 || !valid_points(&r)) return EINVAL;
    uint64_t now = sw_now_ms();
    check_deadline(now);
    if (r.h.time_ms > now || now - r.h.time_ms >= SW_FRESH_MS ||
        (state.report.h.size && (r.h.time_ms < state.report.h.time_ms ||
         (r.h.time_ms == state.report.h.time_ms && r.h.seq <= state.report.h.seq))))
        return EINVAL;
    static const char *postures[] = {"UNKNOWN", "STANDING", "SITTING", "LYING"};
    fprintf(journal, "report %" PRIu32 " %s\n", r.h.seq, postures[r.posture]);
    fflush(journal);
    const struct sw_transition *row = sw_find_transition(state.state,
        r.fall ? SW_EV_FALL : SW_EV_OBSERVATION, SW_IF_FRESH);
    if (row && r.posture != SW_UNKNOWN && r.confidence >= SW_MIN_CONFIDENCE) {
        if (row->action == SW_ASK) {
            uint64_t deadline = now + SW_ANSWER_MS;
            struct itimerspec when = { .it_value = {
                .tv_sec = deadline / 1000,
                .tv_nsec = (deadline % 1000) * 1000000
            }};
            if (timer_settime(timer, TIMER_ABSTIME, &when, NULL) < 0) return errno;
            state.incident = r.h.seq ? r.h.seq : UINT64_C(1) << 32;
            state.deadline_ms = deadline;
        }
        publish(row->to, now);
    } else {
        state.h.time_ms = now;
        ++state.h.seq;
    }
    state.report = r;
    _IO_SET_WRITE_NBYTES(ctp, sizeof(r));
    return EOK;
}

int main(void)
{
    dispatch_t *dpp = dispatch_create();
    if (!dpp) { perror("dispatch"); return 1; }
    resmgr_connect_funcs_t connect;
    resmgr_io_funcs_t io;
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect, _RESMGR_IO_NFUNCS, &io);
    io.read = read_snapshot;
    io.write = write_report;
    iofunc_attr_init(&control, S_IFCHR | 0600, NULL, NULL);
    iofunc_attr_init(&alerts, S_IFCHR | 0400, NULL, NULL);
    if (resmgr_attach(dpp, NULL, SW_ALERT_DEVICE, _FTYPE_ANY, 0, &connect, &io, &alerts) < 0 ||
        resmgr_attach(dpp, NULL, SW_DEVICE, _FTYPE_ANY, 0, &connect, &io, &control) < 0) {
        perror("attach device"); return 1;
    }
    int pulse = pulse_attach(dpp, MSG_FLAG_ALLOC_PULSE, 0, on_timer, NULL);
    int coid = message_connect(dpp, MSG_FLAG_SIDE_CHANNEL);
    if (pulse < 0 || coid < 0) { perror("timer channel"); return 1; }
    struct sigevent event;
    SIGEV_PULSE_INIT(&event, coid, SIGEV_PULSE_PRIO_INHERIT, pulse, 0);
    if (timer_create(CLOCK_MONOTONIC, &event, &timer) < 0) { perror("timer"); return 1; }
    journal = fopen("guard.log", "a");
    dispatch_context_t *ctx = dispatch_context_alloc(dpp);
    if (!journal || !ctx) { perror("start guard"); return 1; }
    for (;;) {
        dispatch_context_t *next = dispatch_block(ctx);
        if (!next) {
            if (errno == EINTR) continue;
            perror("dispatch_block"); return 1;
        }
        ctx = next;
        dispatch_handler(ctx);
    }
}
