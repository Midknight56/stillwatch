/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 * T0 sink. It reads only the alert record and contacts nobody.
 */
#include <fcntl.h>
#include <stdio.h>
#include <inttypes.h>
#include <time.h>
#include <unistd.h>
#include "sw_msgs.h"

int main(void)
{
    int fd = open(SW_ALERT_DEVICE, O_RDONLY);
    FILE *log = fopen("notify.log", "a");
    if (fd < 0 || !log) { perror("open notify"); return 1; }
    uint64_t incident = 0;
    uint8_t level = SW_NO_ALERT;
    const struct timespec pause = {.tv_nsec = 100000000};
    for (;;) {
        struct sw_alert a;
        if (read(fd, &a, sizeof(a)) != sizeof(a) || a.h.kind != SW_ALERT ||
            a.h.size != sizeof(a) || a.h.version != SW_VERSION || a.level > SW_CONTACT) {
            fputs("invalid alert read\n", stderr); return 1;
        }
        if (a.level && (a.incident != incident || a.level != level)) {
            fprintf(log, "alert %" PRIu64 " %s\n", a.incident,
                    a.level == SW_FAMILY ? "FAMILY" : "CONTACT");
            if (fflush(log)) { perror("alert log"); return 1; }
        }
        incident = a.incident;
        level = a.level;
        nanosleep(&pause, NULL);
    }
}
