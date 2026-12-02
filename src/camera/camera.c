/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 * T0 camera. Each line on the private trigger pipe stands for one capture.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <unistd.h>
#include "clock.h"
#include "sw_msgs.h"

static void make_pipe(const char *name)
{
    if (mkfifo(name, 0600) < 0 && errno != EEXIST) {
        perror(name);
        exit(1);
    }
}

int main(void)
{
    make_pipe(SW_FRAME_FIFO);
    make_pipe("trigger");
    int frames = open(SW_FRAME_FIFO, O_WRONLY);
    if (frames < 0) { perror(SW_FRAME_FIFO); return 1; }
    uint32_t seq = 0;
    for (;;) {
        FILE *trigger = fopen("trigger", "r");
        if (!trigger) { perror("trigger"); return 1; }
        char line[32];
        while (fgets(line, sizeof(line), trigger)) {
            struct sw_frame note = {
                .h = {sizeof(note), SW_FRAME, SW_VERSION, ++seq, sw_now_ms()}
            };
            if (write(frames, &note, sizeof(note)) != sizeof(note)) {
                perror("frame note"); return 1;
            }
        }
        if (ferror(trigger)) { perror("trigger read"); return 1; }
        fclose(trigger);
    }
}
