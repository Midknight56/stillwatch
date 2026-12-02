# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Read the bounded shared slot without holding its lock during inference."""

import ctypes as c
import errno
import mmap
import os
import select

import sw_msgs as sw


NOTE_SIZE = sw.FRAME_RECORD.size
SLOT_SIZE = NOTE_SIZE + sw.FRAME_CAPACITY


def valid_note(note):
    size, kind, version, _, _, length, width, height = sw.FRAME_RECORD.unpack(note)
    return ((size, kind, version) == (NOTE_SIZE, sw.FRAME, sw.VERSION)
            and 1 <= length <= sw.FRAME_CAPACITY and width > 0 and height > 0)


def newest_notes(fd):
    """Read only the newest valid note available after each inference."""
    os.set_blocking(fd, False)
    pending = b""
    while True:
        select.select([fd], [], [])
        newest = None
        closed = False
        while True:
            try:
                data = os.read(fd, NOTE_SIZE * 64)
            except BlockingIOError:
                break
            if not data:
                closed = True
                break
            pending += data
            end = len(pending) - len(pending) % NOTE_SIZE
            for offset in range(0, end, NOTE_SIZE):
                note = pending[offset:offset + NOTE_SIZE]
                if valid_note(note):
                    newest = note
            pending = pending[end:]
        if newest is not None:
            yield newest
        if closed:
            if pending:
                raise ValueError("incomplete frame note")
            return


def checked(status, operation):
    if status < 0:
        code = c.get_errno()
        raise OSError(code, operation + ": " + os.strerror(code))
    return status


class FrameSlot:
    def __enter__(self):
        self.lib = c.CDLL(None, use_errno=True)
        self.lib.shm_open.argtypes = (c.c_char_p, c.c_int, c.c_uint)
        self.lib.shm_open.restype = c.c_int
        self.lib.sem_open.argtypes = (c.c_char_p, c.c_int)
        self.lib.sem_open.restype = c.c_void_p
        for name in ("sem_trywait", "sem_post", "sem_close"):
            function = getattr(self.lib, name)
            function.argtypes = (c.c_void_p,)
            function.restype = c.c_int

        fd = checked(self.lib.shm_open(sw.FRAME_SHM.encode(), os.O_RDONLY, 0), "open frame slot")
        try:
            if os.fstat(fd).st_size != SLOT_SIZE:
                raise ValueError("wrong frame slot size")
            self.memory = mmap.mmap(fd, SLOT_SIZE, flags=mmap.MAP_SHARED, prot=mmap.PROT_READ)
        finally:
            os.close(fd)
        self.lock = self.lib.sem_open(sw.FRAME_LOCK.encode(), 0)
        if self.lock in (None, c.c_void_p(-1).value):
            self.memory.close()
            checked(-1, "open frame lock")
        return self

    def __exit__(self, *exc):
        try:
            self.memory.close()
        finally:
            checked(self.lib.sem_close(self.lock), "close frame lock")

    def copy(self, note):
        if not valid_note(note):
            return None
        while self.lib.sem_trywait(self.lock) != 0:
            code = c.get_errno()
            if code == errno.EAGAIN:
                return None
            if code != errno.EINTR:
                checked(-1, "take frame lock")
        try:
            if self.memory[:NOTE_SIZE] != note:
                return None
            length = sw.FRAME_RECORD.unpack(note)[5]
            return self.memory[NOTE_SIZE:NOTE_SIZE + length]
        finally:
            checked(self.lib.sem_post(self.lock), "release frame lock")
