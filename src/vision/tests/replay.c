/* SPDX-License-Identifier: Apache-2.0
 * Copyright 2026 Adrian Ferguson
 * Publish rendered test frames to the private camera slot.
 */
#include <fcntl.h>
#include <semaphore.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>
#include "sw_msgs.h"

static void fail(const char *operation)
{
    perror(operation);
    exit(EXIT_FAILURE);
}

int main(void)
{
    const size_t capacity = sizeof(struct sw_frame) + SW_FRAME_CAPACITY;
    int fd = shm_open(SW_FRAME_SHM, O_CREAT | O_EXCL | O_RDWR, 0600);
    if (fd < 0 || ftruncate(fd, capacity) != 0) fail("create frame slot");
    struct sw_frame *slot = mmap(NULL, capacity, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (slot == MAP_FAILED) fail("map frame slot");
    close(fd);
    sem_t *lock = sem_open(SW_FRAME_LOCK, O_CREAT | O_EXCL, 0600, 1);
    if (lock == SEM_FAILED) fail("create frame lock");
    int pipe = open(SW_FRAME_FIFO, O_WRONLY);
    if (pipe < 0) fail("open frame pipe");

    struct sw_frame note;
    while (fread(&note, 1, sizeof(note), stdin) == sizeof(note)) {
        if (note.jpeg_bytes > SW_FRAME_CAPACITY || sem_wait(lock) != 0)
            fail("lock frame slot");
        *slot = note;
        if (fread(slot + 1, 1, note.jpeg_bytes, stdin) != note.jpeg_bytes)
            fail("read test JPEG");
        if (sem_post(lock) != 0 || write(pipe, &note, sizeof(note)) != sizeof(note))
            fail("write frame note");
    }
    if (ferror(stdin)) fail("read frame note");
    close(pipe);
    sem_close(lock);
    sem_unlink(SW_FRAME_LOCK);
    munmap(slot, capacity);
    shm_unlink(SW_FRAME_SHM);
    return 0;
}
