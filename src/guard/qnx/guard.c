/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 * One dispatch thread owns the core, timer and journal.
 */
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/dispatch.h>
#include <sys/iofunc.h>
#include <sys/neutrino.h>
#include <unistd.h>
#include "clock.h"
#include "settings.h"
#include "states.h"

#define JOURNAL "guard.state"
#define JOURNAL_TEMP "guard.state.new"

static iofunc_attr_t control, alerts;
static struct sw_guard guard;
static timer_t timer;
static FILE *history;

static const uint8_t journal_tag[8] = {'S', 'W', 'G', 0, 1, 0, 0, 0};
struct checkpoint {
    uint8_t tag[sizeof(journal_tag)];
    struct {
        struct sw_state state;
        struct sw_alert alert;
        uint64_t last_incident;
    } snapshot;
};

static struct sw_guard_waits read_waits(FILE *log)
{
    char *data = sw_room_read();
    struct sw_json saved = sw_room_setup(data, "waits");
    struct sw_guard_waits waits = SW_DEFAULT_WAITS;
    const struct {
        const char *name;
        uint32_t *milliseconds;
    } values[] = {
        {"pose", &waits.quiet_ms}, {"answer", &waits.answer_ms}, {"family", &waits.family_ms},
    };
    for (size_t i = 0; i < sizeof(values) / sizeof(values[0]); ++i) {
        struct sw_json field = sw_json_field(saved, values[i].name);
        if (field.start && field.end - field.start <= 3 &&
            field.start + strspn(field.start, "0123456789") == field.end) {
            unsigned seconds = (unsigned)atoi(field.start);
            if (seconds >= 5 && seconds <= 600) {
                *values[i].milliseconds = seconds * 1000;
                continue;
            }
        }
        fprintf(log, "settings: using default %s wait\n", values[i].name);
    }
    free(data);
    return waits;
}

static bool valid_header(const struct sw_header *header, size_t size, uint8_t kind)
{
    return header->size == size && header->kind == kind && header->version == SW_VERSION;
}

static bool valid_report(const struct sw_report *report)
{
    if (!valid_header(&report->h, sizeof(*report), SW_REPORT) ||
        report->posture > SW_LYING || report->fall > 1 ||
        report->object > SW_BOOK || report->confidence > 100)
        return false;

    for (size_t i = 0; i < SW_POINT_COUNT; ++i) {
        const struct sw_point point = report->points[i];
        if ((point.x > 1000 || point.y > 1000) &&
            (point.x != SW_MISSING_POINT || point.y != SW_MISSING_POINT))
            return false;
    }
    return true;
}

static bool valid_checkpoint(const struct checkpoint *saved)
{
    static const uint8_t zero[7];
    static const struct sw_report empty_report;
    const struct sw_state *state = &saved->snapshot.state;
    const struct sw_alert *alert = &saved->snapshot.alert;
    if (memcmp(saved->tag, journal_tag, sizeof(journal_tag)) ||
        !valid_header(&state->h, sizeof(*state), SW_STATE) ||
        !valid_header(&alert->h, sizeof(*alert), SW_ALERT) ||
        memcmp(state->reserved, zero, sizeof(zero)) ||
        memcmp(alert->reserved, zero, sizeof(zero)) ||
        state->state > SW_ALERT_CONTACT ||
        (state->report.h.size ? !valid_report(&state->report) :
         memcmp(&state->report, &empty_report, sizeof(empty_report)) != 0))
        return false;

    if ((state->state == SW_ALERT_CONTACT) != (state->deadline_ms == 0) ||
        (state->state >= SW_CHECKING) != (state->incident != 0) ||
        (state->incident && state->incident != saved->snapshot.last_incident))
        return false;

    if (state->state < SW_ALERT_FAMILY)
        return alert->level == SW_NO_ALERT && alert->incident == 0;
    return alert->incident == state->incident &&
           alert->level == (state->state == SW_ALERT_FAMILY ? SW_FAMILY : SW_CONTACT);
}

static int restore(void)
{
    int fd = open(JOURNAL, O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) {
        if (errno != ENOENT)
            return -1;
        return 0;
    }

    struct checkpoint saved;
    struct stat info;
    int error = 0;
    if (fstat(fd, &info) < 0) {
        error = errno;
    } else if (!S_ISREG(info.st_mode) || info.st_size != sizeof(saved)) {
        error = EBADMSG;
    } else {
        ssize_t count = read(fd, &saved, sizeof(saved));
        if (count < 0)
            error = errno;
        else if (count != sizeof(saved) || !valid_checkpoint(&saved))
            error = EBADMSG;
    }
    if (close(fd) < 0 && !error)
        error = errno;
    if (error) {
        errno = error;
        return -1;
    }
    guard.state = saved.snapshot.state;
    guard.alert = saved.snapshot.alert;
    guard.last_incident = saved.snapshot.last_incident;
    return 0;
}

static int save(void)
{
    struct checkpoint saved = {.snapshot = {guard.state, guard.alert, guard.last_incident}};
    memcpy(saved.tag, journal_tag, sizeof(saved.tag));

    /* An interrupted write leaves the previous checkpoint in place. */
    if (unlink(JOURNAL_TEMP) < 0 && errno != ENOENT)
        return -1;
    int fd = open(JOURNAL_TEMP, O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (fd < 0)
        return -1;
    ssize_t count = write(fd, &saved, sizeof(saved));
    int error = count < 0 ? errno : count != sizeof(saved) ? EIO : 0;
    if (!error && fsync(fd) < 0)
        error = errno;
    if (close(fd) < 0 && !error)
        error = errno;
    if (!error && rename(JOURNAL_TEMP, JOURNAL) < 0)
        error = errno;
    if (error) {
        unlink(JOURNAL_TEMP);
        errno = error;
        return -1;
    }
    return 0;
}

static int arm_deadline(void)
{
    uint64_t deadline = guard.state.deadline_ms;
    struct itimerspec when = {.it_value = {
        .tv_sec = deadline / 1000,
        .tv_nsec = (deadline % 1000) * 1000000
    }};
    return timer_settime(timer, TIMER_ABSTIME, &when, NULL);
}

static void finish_update(const struct sw_state *before, const struct sw_report *accepted)
{
    if (before->h.seq == guard.state.h.seq)
        return;

    /* Commit before replying to a writer or serving the new snapshots. */
    if (save() < 0) {
        perror("save guard journal");
        exit(EXIT_FAILURE);
    }
    if (before->deadline_ms != guard.state.deadline_ms && arm_deadline() < 0) {
        perror("arm guard timer");
        exit(EXIT_FAILURE);
    }

    static const char *const postures[] = {"UNKNOWN", "STANDING", "SITTING", "LYING"};
    static const char *const phases[] = {
        "NORMAL", "UNKNOWN", "CHECKING", "ALERT_FAMILY", "ALERT_CONTACT"
    };
    if (accepted)
        fprintf(history, "report %" PRIu32 " %s\n", accepted->h.seq, postures[accepted->posture]);
    if (before->state != guard.state.state)
        fprintf(history, "state %" PRIu64 " %s\n", guard.state.incident,
                phases[guard.state.state]);
    fflush(history);
}

static int on_timer(message_context_t *ctp, int code, unsigned flags, void *handle)
{
    (void)ctp; (void)code; (void)flags; (void)handle;
    struct sw_state before = guard.state;
    sw_guard_tick(&guard, sw_now_ms());
    finish_update(&before, NULL);
    return 0;
}

static int read_snapshot(resmgr_context_t *ctp, io_read_t *msg, void *handle)
{
    iofunc_ocb_t *ocb = handle;
    int status = iofunc_read_verify(ctp, msg, ocb, NULL);
    if (status != EOK)
        return status;
    if (msg->i.xtype != _IO_XTYPE_NONE)
        return ENOSYS;

    bool read_alert = ocb->attr == &alerts;
    size_t size = read_alert ? sizeof(guard.alert) : sizeof(guard.state);
    if (msg->i.nbytes == 0) {
        _IO_SET_READ_NBYTES(ctp, 0);
        return EOK;
    }
    if ((size_t)msg->i.nbytes < size)
        return EMSGSIZE;
    _IO_SET_READ_NBYTES(ctp, size);
    return _RESMGR_PTR(ctp, read_alert ? (void *)&guard.alert : (void *)&guard.state, size);
}

static int write_record(resmgr_context_t *ctp, io_write_t *msg, void *handle)
{
    iofunc_ocb_t *ocb = handle;
    int status = iofunc_write_verify(ctp, msg, ocb, NULL);
    if (status != EOK)
        return status;
    if (ocb->attr != &control)
        return EACCES;
    if (msg->i.xtype != _IO_XTYPE_NONE)
        return ENOSYS;
    size_t size = msg->i.nbytes;
    union {
        struct sw_report report;
        struct sw_answer answer;
    } record;
    if (size != sizeof(record.report) && size != sizeof(record.answer))
        return EMSGSIZE;
    if (resmgr_msgread(ctp, &record, size, sizeof(msg->i)) != (ssize_t)size)
        return EBADMSG;

    const uint64_t now = sw_now_ms();
    const struct sw_state before = guard.state;
    if (size == sizeof(record.report)) {
        if (!valid_report(&record.report))
            return EINVAL;
        bool accepted = sw_guard_report(&guard, &record.report, now);
        finish_update(&before, accepted ? &record.report : NULL);
        if (!accepted)
            return EINVAL;
    } else {
        static const uint8_t zero[7];
        const struct sw_answer *answer = &record.answer;
        if (!valid_header(&answer->h, sizeof(*answer), SW_ANSWER) || answer->reply > SW_ACK ||
            memcmp(answer->reserved, zero, sizeof(zero)))
            return EINVAL;
        sw_guard_answer(&guard, answer, now);
        finish_update(&before, NULL);
    }
    _IO_SET_WRITE_NBYTES(ctp, size);
    return EOK;
}

int main(void)
{
    umask(0077);
    /* Keep the lock until exit so two processes cannot replace the same checkpoint. */
    int lock = open("guard.lock", O_WRONLY | O_CREAT | O_NOFOLLOW, 0600);
    struct flock exclusive = {.l_type = F_WRLCK, .l_whence = SEEK_SET};
    if (lock < 0 || fcntl(lock, F_SETLK, &exclusive) < 0) {
        perror("lock guard journal");
        return 1;
    }
    history = fopen("guard.log", "a");
    if (!history) {
        perror("open guard log");
        return 1;
    }
    struct sw_guard_waits waits = read_waits(history);
    fflush(history);
    uint64_t now = sw_now_ms();
    sw_guard_init_with_waits(&guard, now, &waits);
    if (restore() < 0) {
        perror("restore guard journal");
        return 1;
    }
    sw_guard_tick(&guard, now);
    if (save() < 0) {
        perror("save guard journal");
        return 1;
    }

    dispatch_t *dpp = dispatch_create();
    if (!dpp) {
        perror("dispatch");
        return 1;
    }
    int pulse = pulse_attach(dpp, MSG_FLAG_ALLOC_PULSE, 0, on_timer, NULL);
    int coid = message_connect(dpp, MSG_FLAG_SIDE_CHANNEL);
    if (pulse < 0 || coid < 0) {
        perror("timer channel");
        return 1;
    }
    struct sigevent event;
    SIGEV_PULSE_INIT(&event, coid, SIGEV_PULSE_PRIO_INHERIT, pulse, 0);
    if (timer_create(CLOCK_MONOTONIC, &event, &timer) < 0 || arm_deadline() < 0) {
        perror("start guard timer");
        return 1;
    }

    resmgr_connect_funcs_t connect;
    resmgr_io_funcs_t io;
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect, _RESMGR_IO_NFUNCS, &io);
    io.read = read_snapshot;
    io.write = write_record;
    iofunc_attr_init(&control, S_IFCHR | 0600, NULL, NULL);
    iofunc_attr_init(&alerts, S_IFCHR | 0400, NULL, NULL);
    if (resmgr_attach(dpp, NULL, SW_ALERT_DEVICE, _FTYPE_ANY, 0, &connect, &io, &alerts) < 0 ||
        resmgr_attach(dpp, NULL, SW_DEVICE, _FTYPE_ANY, 0, &connect, &io, &control) < 0) {
        perror("attach guard devices");
        return 1;
    }
    dispatch_context_t *ctx = dispatch_context_alloc(dpp);
    if (!ctx) {
        perror("allocate dispatch context");
        return 1;
    }
    for (;;) {
        dispatch_context_t *next = dispatch_block(ctx);
        if (!next) {
            if (errno == EINTR)
                continue;
            perror("dispatch_block");
            return 1;
        }
        ctx = next;
        dispatch_handler(ctx);
    }
}
