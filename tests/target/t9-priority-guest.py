# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Feed scripted falls through vision and record the matching relay receipts."""
from contextlib import ExitStack, contextmanager
from base64 import urlsafe_b64encode
import csv
import errno
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import signal
import subprocess
import sys
from threading import Condition, Thread
from time import monotonic, monotonic_ns, sleep

import sw_msgs as sw


ANSWER_MS = 5000
MARGIN_MS = 750
LOAD_TAIL_MS = 1200
HOME = "t9"
KEY = bytes(32)
KEY_TEXT = urlsafe_b64encode(KEY).rstrip(b"=").decode("ascii")
CONTACTS = Path("/etc/stillwatch/contacts.conf")
ROWS = ("setting trial incident busy_since_ms fall_ms vision_stopped_ms deadline_ms "
        "spin_start_ms spin_end_ms receipt_ms elapsed_ms").split()


def now_ms():
    return monotonic_ns() // 1_000_000


class Relay(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status):
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        if self.path != "/v1/alert" or not 0 < length < 128:
            self.reply(400)
            return
        body = self.rfile.read(length)
        stamp = now_ms()
        signed = f"POST\n{self.path}\n{HOME}\n{self.headers.get('X-Time')}\n".encode() + body
        mac = hmac.new(KEY, signed, hashlib.sha256).hexdigest()
        with self.server.changed:
            if (self.headers.get("X-Home") != HOME or
                    not hmac.compare_digest(mac, self.headers.get("X-Signature", "")) or
                    body != self.server.expected):
                self.server.unexpected = True
                self.server.changed.notify_all()
                self.reply(403)
                return
            duplicate = self.server.receipt is not None
            if not duplicate:
                self.server.receipt = stamp
                self.server.changed.notify_all()
        self.reply(200 if duplicate else 201)

    def do_GET(self):
        self.reply(200 if self.path.startswith("/v1/status/") else 404)


@contextmanager
def relay():
    with HTTPServer(("127.0.0.1", 0), Relay) as server:
        server.changed = Condition()
        server.expected = None
        server.receipt = None
        server.unexpected = False
        CONTACTS.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(CONTACTS, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as contacts:
            contacts.write(f"RELAY_URL=http://127.0.0.1:{server.server_port}\n"
                           f"HOME_ID={HOME}\nHOME_KEY={KEY_TEXT}\n"
                           "SMTP_URL=smtp://127.0.0.1:1\n")
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()
            CONTACTS.unlink()


@contextmanager
def process(*args, **options):
    child = subprocess.Popen(args, **options)
    try:
        yield child
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=5)


def state(fd):
    row = sw.STATE_RECORD.unpack(os.read(fd, sw.STATE_RECORD.size))
    if row[:3] != (sw.STATE_RECORD.size, sw.STATE, sw.VERSION):
        raise RuntimeError("unexpected guard state")
    return row


def wait_for(check, what):
    until = monotonic() + 3
    while monotonic() < until:
        result = check()
        if result:
            return result
        sleep(0.01)
    raise RuntimeError(f"did not see {what}")


def wait_stopped(vision):
    pid, status = os.waitpid(vision.pid, os.WNOHANG | os.WUNTRACED)
    if not pid:
        return False
    if not os.WIFSTOPPED(status) or os.WSTOPSIG(status) != signal.SIGSTOP:
        raise RuntimeError("vision did not stop with SIGSTOP")
    return True


def open_frames(vision):
    if vision.poll() is not None:
        raise RuntimeError("scripted vision exited before opening the frame pipe")
    try:
        return os.open(sw.FRAME_FIFO, os.O_WRONLY | os.O_NONBLOCK)
    except OSError as error:
        if error.errno != errno.ENXIO:
            raise


def feed_fall(number, frames, control, fall):
    frame = sw.FRAME_RECORD.pack(sw.FRAME_RECORD.size, sw.FRAME, sw.VERSION,
                                 number, fall, 0, 0, 0)
    if os.write(frames, frame) != len(frame):
        raise RuntimeError("short frame write")

    def check_fall():
        row = state(control)
        report = sw.REPORT_RECORD.unpack(row[8])
        if row[7] == sw.CHECKING and report[3:5] == (number, fall) and report[6] == 1:
            return row[5], row[6]

    incident, deadline = wait_for(check_fall, "the scripted fall in the guard")
    if not 0 <= deadline - fall - ANSWER_MS < 500:
        raise RuntimeError("guard did not start the configured answer wait")
    return incident, deadline


def trial(server, number, vision, frames, control):
    with process("./load", "busy", stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as busy:
        busy_since = int(busy.stdout.readline())
        fall = now_ms()
        incident, deadline = feed_fall(number, frames, control, fall)
        vision.send_signal(signal.SIGSTOP)
        wait_for(lambda: wait_stopped(vision), "vision stop")
        stopped = now_ms()
        busy.stdin.write(f"{deadline}\n")
        busy.stdin.flush()
        with server.changed:
            server.expected = f'{{"id":"sw-{incident}-1"}}'.encode()
            server.receipt = None
            server.changed.wait_for(lambda: server.receipt is not None or server.unexpected,
                                    (deadline - now_ms() + LOAD_TAIL_MS + 1500) / 1000)
            if server.unexpected:
                raise RuntimeError("relay rejected an unexpected family record")
            receipt = server.receipt
        output, _ = busy.communicate(timeout=4)
        if busy.returncode:
            raise RuntimeError("test workload exited early")
    start, end = map(int, output.split())
    if not busy_since <= fall <= stopped < start < deadline < fall + ANSWER_MS + MARGIN_MS < end:
        raise RuntimeError(f"trial {number} workload did not cover the answer limit "
                           f"(fall {fall}, stop {stopped}, spin {start} to {end}, deadline {deadline})")
    if receipt is not None and receipt < deadline:
        raise RuntimeError("family alert arrived before the answer deadline")

    # Reset only after the relay had a chance to receive the alert.
    row = state(control)
    if row[5] != incident or row[7] != sw.ALERT_FAMILY:
        raise RuntimeError("wrong incident phase after the answer wait")
    ack = sw.ANSWER_RECORD.pack(sw.ANSWER_RECORD.size, sw.ANSWER, sw.VERSION,
                                number, now_ms(), incident, sw.ACK)
    if os.write(control, ack) != len(ack) or state(control)[5] != 0:
        raise RuntimeError("could not reset the incident")
    vision.send_signal(signal.SIGCONT)
    return (number, incident, busy_since, fall, stopped, deadline, start, end, receipt,
            None if receipt is None else receipt - fall)


def main(setting, count):
    # The launch wrapper starts both settings at 8. Only the guard can raise itself.
    expected = 8 if setting == "low" else 18
    arguments = ["--test-low-priority"] if setting == "low" else []
    room = Path("room.json")
    room.write_text('{"stillwatch_web":{"waits":{"pose":600,"answer":5,"family":60}}}\n')
    os.environ["SW_ROOM"] = str(room.resolve())
    Path("/tmp/stillwatch").mkdir(exist_ok=True)
    if not Path(sw.FRAME_FIFO).exists():
        os.mkfifo(sw.FRAME_FIFO, 0o600)
    script = Path("falls.csv")
    script.write_text("posture,fall,object,confidence\n" + "LYING,1,NO_OBJECT,100\n" * count)

    with ExitStack() as stack:
        server = stack.enter_context(relay())
        guard = stack.enter_context(process("./load", "run", "1", "8", "./sw-guard", *arguments))
        control = sw.open_device(sw.DEVICE, os.O_RDWR, timeout=15)
        stack.callback(os.close, control)
        observed = subprocess.check_output(["./load", "probe", str(guard.pid)], text=True).strip()
        if observed != f"RR {expected}":
            raise RuntimeError(f"{setting} guard priority was {observed}, expected RR {expected}")
        notify = stack.enter_context(process("./load", "run", "0", "12", "./sw-notify", "--relay"))
        vision = stack.enter_context(process(sys.executable, "-Bu", "../sw-vision.py", str(script)))
        frames = wait_for(lambda: open_frames(vision), "vision open the frame pipe")
        stack.callback(os.close, frames)
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(["T9 record " + ROWS[0], *ROWS[1:]])
        for number in range(1, count + 1):
            if any(child.poll() is not None for child in (guard, notify, vision)):
                raise RuntimeError("a test process exited")
            row = trial(server, number, vision, frames, control)
            writer.writerow(["T9 record " + setting, *row])
            if number == 1 and (row[-1] is None or row[-1] > ANSWER_MS + MARGIN_MS):
                print(f"FAIL Stillwatch {setting} trial 1 missed the {ANSWER_MS + MARGIN_MS} ms limit")
            if number % 20 == 0:
                print(f"T9 {setting} progress {number} of {count}")
        print(f"T9 {setting} verified {count} vision stops and round robin guard priority {expected}")


if __name__ == "__main__":
    os.umask(0o077)
    main(sys.argv[1], int(sys.argv[2]))
