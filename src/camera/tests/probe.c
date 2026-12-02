/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 */
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <semaphore.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include "clock.h"
#include "sw_msgs.h"

#define SLOT_SIZE (sizeof(struct sw_frame) + SW_FRAME_CAPACITY)

static int notes;
static sem_t *lock;
static const struct sw_frame *slot;

static void require(int ok, const char *message)
{
    if (!ok) {
        fprintf(stderr, "FAIL %s\n", message);
        exit(1);
    }
}

static void pause_ms(long ms)
{
    struct timespec delay = {0, ms * 1000000};
    while (nanosleep(&delay, &delay) < 0 && errno == EINTR) {}
}

static void open_notes(void)
{
    uint64_t end = sw_now_ms() + 5000;
    do {
        notes = open(SW_FRAME_FIFO, O_RDONLY | O_NONBLOCK);
        if (notes >= 0) {
            struct stat info;
            require(fstat(notes, &info) == 0 && S_ISFIFO(info.st_mode) &&
                    (info.st_mode & 0777) == 0600, "private frame pipe");
            return;
        }
        pause_ms(5);
    } while (sw_now_ms() < end);
    require(0, "real JPEG and matching sequence did not appear in the private slot");
}

static void open_slot(void)
{
    uint64_t end = sw_now_ms() + 5000;
    do {
        int fd = shm_open(SW_FRAME_SHM, O_RDONLY, 0);
        if (fd >= 0) {
            struct stat info;
            require(fstat(fd, &info) == 0 && (info.st_mode & 0777) == 0600,
                    "private shared slot");
            if (info.st_size == SLOT_SIZE) {
                slot = mmap(NULL, SLOT_SIZE, PROT_READ, MAP_SHARED, fd, 0);
                require(slot != MAP_FAILED, "map private slot");
            }
            close(fd);
            if (slot) {
                lock = sem_open(SW_FRAME_LOCK, 0);
                if (lock != SEM_FAILED)
                    return;
                munmap((void *)slot, SLOT_SIZE);
                slot = NULL;
            }
        }
        pause_ms(5);
    } while (sw_now_ms() < end);
    require(0, "real JPEG and matching sequence did not appear in the private slot");
}

static int read_note(struct sw_frame *note)
{
    ssize_t count = read(notes, note, sizeof(*note));
    if (count == 0 || (count < 0 && (errno == EAGAIN || errno == EINTR)))
        return 0;
    require(count == sizeof(*note), "whole frame note");
    return 1;
}

static void check_header(const struct sw_frame *note)
{
    require(note->h.size == sizeof(*note) && note->h.kind == SW_FRAME &&
            note->h.version == SW_VERSION && note->h.seq && note->h.time_ms &&
            note->h.time_ms <= sw_now_ms(), "frame note version, sequence and capture time");
}

static struct sw_frame next_jpeg(uint64_t deadline)
{
    struct sw_frame note;
    do {
        if (read_note(&note)) {
            check_header(&note);
            require(sem_wait(lock) == 0, "take slot lock");
            if (!memcmp(slot, &note, sizeof(note))) {
                const unsigned char *jpeg = (const unsigned char *)(slot + 1);
                size_t len = note.jpeg_bytes;
                require(len >= 4 && len <= SW_FRAME_CAPACITY &&
                        jpeg[0] == 0xff && jpeg[1] == 0xd8 &&
                        jpeg[len - 2] == 0xff && jpeg[len - 1] == 0xd9,
                        "real JPEG and matching sequence in the private slot");
                require(sem_post(lock) == 0, "release slot lock");
                return note;
            }
            require(sem_post(lock) == 0, "release replaced slot");
        } else {
            pause_ms(2);
        }
    } while (sw_now_ms() < deadline);
    require(0, "real JPEG and matching sequence did not appear in the private slot");
    return (struct sw_frame){0};
}

static void clip(void)
{
    enum { FRAME_COUNT = 900 };
    uint64_t end = sw_now_ms() + 65000;
    struct sw_frame first = next_jpeg(end);
    struct sw_frame prior = first;
    require(first.width == 640 && first.height == 480, "synthetic image dimensions");
    puts("PASS real JPEG and matching sequence in the private slot");
    fflush(stdout);
    for (int i = 1; i < FRAME_COUNT; ++i) {
        struct sw_frame note = next_jpeg(end);
        require(note.h.seq == prior.h.seq + 1 && note.h.time_ms >= prior.h.time_ms,
                "ordered captures at clip rate");
        require(note.width == first.width && note.height == first.height,
                "dimensions for each clip frame");
        double drift = (double)(note.h.time_ms - first.h.time_ms) - (1000.0 * i / 15);
        require(drift >= -500 && drift <= 500, "capture drift within C2 limit");
        prior = note;
    }
    double fps = 1000.0 * (FRAME_COUNT - 1) / (prior.h.time_ms - first.h.time_ms);
    require(fps >= 14.7 && fps <= 15.3, "capture rate within two percent");
    printf("PASS %d ordered Stillwatch captures at %.2f frames per second\n", FRAME_COUNT, fps);
}

static void pressure(void)
{
    next_jpeg(sw_now_ms() + 2000);
    require(sem_wait(lock) == 0, "hold slot lock");
    struct sw_frame held = *slot;
    pause_ms(350);
    require(!memcmp(slot, &held, sizeof(held)), "busy slot was skipped");
    struct sw_frame queued;
    while (read_note(&queued)) {}
    require(sem_post(lock) == 0, "release busy slot");
    uint64_t end = sw_now_ms() + 2000;
    while (!read_note(&queued)) {
        require(sw_now_ms() < end, "note arrived after lock release");
        pause_ms(2);
    }
    check_header(&queued);
    require(queued.h.seq > held.h.seq + 1, "busy slot skipped captures instead of blocking");

    pause_ms(250);
    require(sem_wait(lock) == 0, "hold slot while filling the pipe");
    held = *slot;
    int filler = open(SW_FRAME_FIFO, O_WRONLY | O_NONBLOCK);
    require(filler >= 0, "open test note writer");
    struct sw_frame marker = {0};
    int full = 0;
    for (size_t i = 0; i < (4 * 1024 * 1024) / sizeof(marker); ++i) {
        ssize_t n = write(filler, &marker, sizeof(marker));
        if (n < 0 && errno == EAGAIN) {
            full = 1;
            break;
        }
        require(n == sizeof(marker), "fill frame pipe with whole notes");
    }
    require(full, "fill frame pipe");
    require(sem_post(lock) == 0, "release slot after filling the pipe");
    pause_ms(350);
    require(sem_wait(lock) == 0, "check newest slot with full pipe");
    require(slot->h.seq > held.h.seq + 1, "new frames replaced the slot despite full pipe");
    struct sw_frame full_slot = *slot;
    int replaced = 0;
    while (read_note(&queued)) {
        if (queued.h.kind == SW_FRAME && queued.h.seq < full_slot.h.seq)
            replaced = 1;
        require(queued.h.seq != full_slot.h.seq, "full pipe dropped the newest note");
    }
    require(replaced, "older queued note no longer matches the slot");
    close(filler);
    require(sem_post(lock) == 0, "release newest slot");
    struct sw_frame resumed = next_jpeg(sw_now_ms() + 2000);
    require(resumed.h.seq > full_slot.h.seq, "note delivery resumed after drainage");
    puts("PASS skipped busy slot, dropped full pipe notes and detected a replaced note");
}

static void quiet(void)
{
    pause_ms(300);
    require(sem_wait(lock) == 0, "check slot after disconnect");
    struct sw_frame held = *slot;
    require(sem_post(lock) == 0, "release slot after disconnect");
    pause_ms(400);
    require(sem_wait(lock) == 0, "recheck disconnected slot");
    require(held.h.seq && !memcmp(slot, &held, sizeof(held)), "slot stayed put on disconnect");
    require(sem_post(lock) == 0, "release disconnected slot");
    printf("%" PRIu32 " %" PRIu64 "\n", held.h.seq, held.h.time_ms);
}

static void scripted(void)
{
    require(mkfifo("trigger", 0600) == 0 || errno == EEXIST, "scripted trigger exists");
    int trigger = -1;
    uint64_t end = sw_now_ms() + 5000;
    do {
        trigger = open("trigger", O_WRONLY | O_NONBLOCK);
        if (trigger >= 0)
            break;
        pause_ms(5);
    } while (sw_now_ms() < end);
    require(trigger >= 0 && write(trigger, "frame\n", 6) == 6, "send scripted trigger");
    close(trigger);
    struct sw_frame note;
    while (!read_note(&note)) {
        require(sw_now_ms() < end, "scripted note received");
        pause_ms(5);
    }
    check_header(&note);
    require(note.h.seq == 1 && !note.jpeg_bytes && !note.width && !note.height,
            "scripted note without pixels");
    puts("PASS scripted input still publishes a note without pixels");
}

int main(int argc, char **argv)
{
    require(argc >= 2, "test mode");
    open_notes();
    if (!strcmp(argv[1], "scripted")) {
        scripted();
        return 0;
    }
    open_slot();
    if (!strcmp(argv[1], "clip"))
        clip();
    else if (!strcmp(argv[1], "pressure"))
        pressure();
    else if (!strcmp(argv[1], "quiet"))
        quiet();
    else {
        require(argc == 4, "disconnect baseline");
        uint32_t seq = strtoul(argv[2], NULL, 10);
        uint64_t stamp = strtoull(argv[3], NULL, 10);
        struct sw_frame note = next_jpeg(sw_now_ms() + 8000);
        require(note.h.time_ms > stamp, "fresh capture after disconnect");
        if (!strcmp(argv[1], "bounds")) {
            require(note.h.seq == seq + 1 && note.jpeg_bytes == SW_FRAME_CAPACITY &&
                    note.width == 17 && note.height == 19, "length bounds and rejected parts");
            puts("PASS rejected invalid parts and accepted a JPEG at the slot limit");
        } else {
            require(!strcmp(argv[1], "recovered") && note.h.seq > seq + 1 &&
                    note.width == 640 && note.height == 480, "ordered recovery on synthetic stream");
            puts("PASS synthetic stream recovered without resetting the capture sequence");
        }
    }
    return 0;
}
