/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 * Launch parts with the right credentials and reset private frame resources.
 */
#include <errno.h>
#include <grp.h>
#include <semaphore.h>
#include <spawn.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/procmgr.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include "sw_msgs.h"

enum { CAMERA_USER = 7101, SERVICE_USER = 7102, WEB_USER = 7103, LOCK_SAMPLES = 20 };

extern char **environ;

static int deny_network(void)
{
    int id = procmgr_ability_lookup("network/jailroot");
    if (id < 0 || ((unsigned)id & PROCMGR_AID_UNCREATED)) {
        fputs("network ability unavailable\n", stderr);
        return -1;
    }
    unsigned flags = PROCMGR_ADN_ROOT | PROCMGR_ADN_NONROOT | PROCMGR_AOP_DENY |
                     PROCMGR_AOP_LOCK | PROCMGR_AOP_INHERIT_YES;
    int err = procmgr_ability(0, flags | (unsigned)id, PROCMGR_AID_EOL);
    if (err) fprintf(stderr, "network restriction: %s\n", strerror(err));
    return err ? -1 : 0;
}

static int stock_user(const char *role, uid_t user)
{
    if (user == 0)
        return 0;
    if (strcmp(role, "guard") == 0) {
        unsigned flags = PROCMGR_ADN_NONROOT | PROCMGR_AOP_ALLOW | PROCMGR_AOP_INHERIT_YES;
        int err = procmgr_ability(0, flags | PROCMGR_AID_PATHSPACE,
                                flags | PROCMGR_AID_PUBLIC_CHANNEL, PROCMGR_AID_EOL);
        if (err) {
            fprintf(stderr, "guard permissions: %s\n", strerror(err));
            return -1;
        }
    }
    if (setgroups(0, NULL) < 0 || setgid(user == WEB_USER ? SERVICE_USER : user) < 0 ||
        setuid(user) < 0) {
        perror("drop launch user");
        return -1;
    }
    return 0;
}

static int reset_frame(void)
{
    if ((sem_unlink(SW_FRAME_LOCK) < 0 && errno != ENOENT) ||
        (shm_unlink(SW_FRAME_SHM) < 0 && errno != ENOENT)) {
        perror("reset frame area");
        return -1;
    }
    return 0;
}

static int restart_camera(void)
{
    const char *monitor = "/dev/slm-stillwatch";
    const struct timespec delay = {0, 50000000};
    for (int attempt = 0; access(monitor, F_OK) < 0; ++attempt) {
        if (errno != ENOENT || attempt == 40) {
            perror("wait for Stillwatch monitor");
            return -1;
        }
        nanosleep(&delay, NULL);
    }
    char *args[] = {"slmctl", "-n", (char *)monitor, "restart sw-camera", NULL};
    pid_t child;
    int err = posix_spawnp(&child, args[0], NULL, NULL, args, environ);
    if (err) {
        fprintf(stderr, "request frame repair: %s\n", strerror(err));
        return -1;
    }
    int status;
    pid_t result;
    do {
        result = waitpid(child, &status, 0);
    } while (result < 0 && errno == EINTR);
    return result == child && WIFEXITED(status) && WEXITSTATUS(status) == 0 ? 0 : -1;
}

static int watch_frame(void)
{
    unsigned locked = 0;
    for (;;) {
        int value = 1;
        sem_t *lock = sem_open(SW_FRAME_LOCK, 0);
        if (lock == SEM_FAILED) {
            if (errno != ENOENT) {
                perror("open frame lock for repair");
                return 1;
            }
        } else {
            int observed = sem_getvalue(lock, &value);
            if (observed < 0)
                perror("read frame lock for repair");
            if (sem_close(lock) < 0 || observed < 0)
                return 1;
        }
        locked = value <= 0 ? locked + 1 : 0;
        if (locked == LOCK_SAMPLES) {
            if (restart_camera() < 0) {
                fputs("could not request frame repair\n", stderr);
                return 1;
            }
            locked = 0;
        }
        struct timespec delay = {0, 100000000};
        while (nanosleep(&delay, &delay) < 0 && errno == EINTR) {}
    }
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "watch-frame") == 0)
        return watch_frame();

    int program = 1;
    if (argc >= 4 && (strcmp(argv[1], "stock") == 0 || strcmp(argv[1], "typed") == 0)) {
        int stock = strcmp(argv[1], "stock") == 0;
        const char *role = argv[2];
        uid_t user;
        int local;
        if (strcmp(role, "camera") == 0) {
            user = CAMERA_USER;
            local = 0;
        } else if (strcmp(role, "vision") == 0) {
            user = 0;
            local = 1;
        } else if (strcmp(role, "web") == 0) {
            user = WEB_USER;
            local = 0;
        } else if (strcmp(role, "guard") == 0 || strcmp(role, "voice") == 0 ||
                   strcmp(role, "send") == 0) {
            user = SERVICE_USER;
            local = strcmp(role, "send") != 0;
        } else {
            return 2;
        }
        program = 3;
        if (argv[program][0] != '/')
            return 2;
        if (stock && ((local && deny_network() < 0) || stock_user(role, user) < 0))
            return 1;
        if (geteuid() != user) {
            fputs("unexpected launch user\n", stderr);
            return 1;
        }
        if (user == CAMERA_USER && reset_frame() < 0)
            return 1;
    } else {
        if (argc < 2 || argv[1][0] != '/')
            return 2;
        if (deny_network() < 0)
            return 1;
    }
    execv(argv[program], argv + program);
    perror("start local part");
    return 1;
}
