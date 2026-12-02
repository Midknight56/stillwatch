#define _POSIX_C_SOURCE 200809L

#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <time.h>
#include <unistd.h>

int main(void)
{
    FILE *log = fopen("/tmp/e1c6/heartbeat.log", "a");
    if (log == NULL) {
        perror("open heartbeat log");
        return 1;
    }

    const long pid = (long)getpid();
    for (;;) {
        struct timespec now;
        if (clock_gettime(CLOCK_MONOTONIC, &now) == -1) {
            perror("read heartbeat clock");
            return 1;
        }
        int64_t stamp = (int64_t)now.tv_sec * 1000000000 + now.tv_nsec;
        if (fprintf(log, "%ld %" PRId64 "\n", pid, stamp) < 0 || fflush(log) == EOF) {
            perror("write heartbeat");
            return 1;
        }

        struct timespec remaining = {1, 0};
        while (nanosleep(&remaining, &remaining) == -1) {
            if (errno != EINTR) {
                perror("wait for next heartbeat");
                return 1;
            }
        }
    }
}
