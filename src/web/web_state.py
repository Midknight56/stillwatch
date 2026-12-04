# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Read guard records and keep a small local history of observed changes."""

from collections import deque
from datetime import date, datetime
import json
import os
import re
from struct import error as RecordError
import sys
import threading
import time

import sw_msgs as wire
from web_setup import save_json


PHASES = ("Normal", "Unknown", "Checking", "Family alert", "Emergency contact alert")
POSTURES = ("Unknown", "Standing", "Sitting", "Lying")
OBJECTS = (None, "Cup", "Phone", "Book")
LEVELS = ("None", *PHASES[wire.ALERT_FAMILY:])
FRESH_MS = 2000
MAX_EVENTS = 4096
MAX_ALERTS = 128
RETENTION = 7 * 24 * 60 * 60
GUARD_ALERT = re.compile(rb"state ([1-9][0-9]{0,19}) (ALERT_FAMILY|ALERT_CONTACT)\n")


def now_ms():
    return time.monotonic_ns() // 1_000_000


def read_record(path, shape, kind):
    fd = wire.open_device(path, os.O_RDONLY)
    try:
        data = shape.unpack(os.read(fd, shape.size))
    finally:
        os.close(fd)
    if data[:3] != (shape.size, kind, wire.VERSION):
        raise ValueError("Unknown guard record")
    return data


def write_fine(incident):
    record = wire.ANSWER_RECORD.pack(
        wire.ANSWER_RECORD.size, wire.ANSWER, wire.VERSION, 1, now_ms(), incident, wire.FINE
    )
    fd = wire.open_device(wire.DEVICE, os.O_WRONLY)
    try:
        if os.write(fd, record) != len(record):
            raise OSError("Incomplete answer record")
    finally:
        os.close(fd)


def decode_pose(raw):
    if not any(raw):
        return None
    size, kind, version, sequence, stamp, posture, fall, obj, confidence, *points = wire.REPORT_RECORD.unpack(raw)
    if ((size, kind, version) != (wire.REPORT_RECORD.size, wire.REPORT, wire.VERSION)
            or posture >= len(POSTURES) or obj >= len(OBJECTS) or fall > 1 or confidence > 100):
        raise ValueError("Unknown pose record")
    return stamp, confidence, {
        # The report number tells the page that vision wrote a new camera picture.
        "report": str(sequence), "posture": POSTURES[posture], "fall": bool(fall), "object": OBJECTS[obj],
        "points": [[x, y] if x <= 1000 and y <= 1000 else None
                   for x, y in zip(points[::2], points[1::2])],
    }


def load_events(path):
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return deque(maxlen=MAX_EVENTS)
    except (OSError, ValueError):
        print("Could not read the Stillwatch day timeline", file=sys.stderr)
        return deque(maxlen=MAX_EVENTS)
    events = []
    for event in saved if isinstance(saved, list) else ():
        if (isinstance(event, dict) and set(event) == {"stamp", "state", "posture", "incident"}
                and type(event["stamp"]) in (float, int)
                and time.time() - RETENTION <= event["stamp"] <= time.time()
                and event["state"] in PHASES and event["posture"] in (*POSTURES, None)
                and isinstance(event["incident"], str) and event["incident"].isascii()
                and event["incident"].isdecimal() and len(event["incident"]) <= 20):
            events.append(event)
    return deque(events, maxlen=MAX_EVENTS)


class GuardLog:
    def __init__(self, path):
        self.path = path
        self.identity = None
        self.offset = 0
        self.alerts = deque(maxlen=MAX_ALERTS)

    def refresh(self):
        with self.path.open("rb") as journal:
            info = os.fstat(journal.fileno())
            identity = (info.st_dev, info.st_ino)
            if self.identity != identity or info.st_size < self.offset:
                self.identity, self.offset = identity, 0
                self.alerts.clear()
            journal.seek(self.offset)
            for line in journal:
                if not line.endswith(b"\n"):
                    break
                self.offset += len(line)
                match = GUARD_ALERT.fullmatch(line)
                if match:
                    incident, phase = match.groups()
                    label = LEVELS[wire.FAMILY if phase == b"ALERT_FAMILY" else wire.CONTACT]
                    self.alerts.append((incident.decode("ascii"), label))


class Observer:
    def __init__(self, data_dir, guard_log=None, *, read=read_record, answer=write_fine):
        self.path = data_dir / "web-history.json"
        self.events = load_events(self.path)
        self.guard_log = GuardLog(guard_log or data_dir / "guard.log")
        self.lock = threading.Lock()
        self.state = None
        self.report = None
        self.level = wire.NO_ALERT
        self.available = False
        self.dirty = False
        self.read = read
        self.answer = answer

    def sample(self):
        try:
            state = self.read(wire.DEVICE, wire.STATE_RECORD, wire.STATE)
            alert = self.read(wire.ALERT_DEVICE, wire.ALERT_RECORD, wire.ALERT)
            report = decode_pose(state[8])
            if state[7] >= len(PHASES) or alert[6] >= len(LEVELS):
                raise ValueError("Unknown state or alert")
        except (OSError, RecordError, ValueError):
            self.available = False
            return
        self.state, self.report, self.available = state, report, True
        # The two device reads can straddle a transition. Only combine matching records.
        level = state[7] - wire.CHECKING if state[7] > wire.CHECKING else wire.NO_ALERT
        self.level = level if (alert[5], alert[6]) == (state[5] if level else 0, level) else None
        now = time.time()
        previous = self.events[-1] if self.events else None
        event = {"state": PHASES[state[7]], "incident": str(state[5]),
                 "posture": report[2]["posture"] if report else None}
        if previous is None or any(previous[key] != value for key, value in event.items()):
            entered_alert = self.level and (previous is None or
                any(previous[key] != event[key] for key in ("state", "incident")))
            stamp = alert[4] if entered_alert else state[4]
            age = max(0, now_ms() - stamp) / 1000
            self.events.append({"stamp": now - min(age, RETENTION), **event})
            self.dirty = True
        while self.events and now - self.events[0]["stamp"] > RETENTION:
            self.events.popleft()
            self.dirty = True

    def run(self, stop):
        storage_problem = False
        while not stop.is_set():
            with self.lock:
                self.sample()
                try:
                    self.guard_log.refresh()
                except OSError:
                    pass
                if self.dirty:
                    try:
                        save_json(self.path, list(self.events))
                    except OSError:
                        if not storage_problem:
                            print("Could not save the Stillwatch day timeline", file=sys.stderr)
                        storage_problem = True
                    else:
                        storage_problem = False
                        self.dirty = False
            stop.wait(0.25)

    def fine(self, incident):
        with self.lock:
            state = self.read(wire.DEVICE, wire.STATE_RECORD, wire.STATE)
            if state[5] != incident or state[7] != wire.CHECKING:
                return False
            self.answer(incident)
            self.sample()
            if not self.available:
                raise OSError("Guard snapshot unavailable after answer")
            return self.state[5] != incident

    def view(self, day):
        with self.lock:
            state, report, available = self.state, self.report, self.available
            level = self.level
            events, journal = list(self.events), list(self.guard_log.alerts)
        if not available:
            health = "Guard unavailable"
        elif report is None:
            health = "Waiting for a pose"
        elif not 0 <= now_ms() - report[0] < FRESH_MS:
            health = "Last pose is old"
        elif report[1] < 60 or report[2]["posture"] == "Unknown":
            health = "Pose unclear"
        else:
            health = "Pose current"

        day = day or date.today().isoformat()
        timeline = []
        observed_alerts = {}
        for event in events:
            stamp = datetime.fromtimestamp(event["stamp"]).astimezone()
            label = event["state"]
            if label in LEVELS[1:]:
                observed_alerts.setdefault((event["incident"], label), stamp.isoformat(timespec="seconds"))
            if stamp.date().isoformat() == day:
                timeline.append({
                    "time": stamp.isoformat(timespec="seconds"), "state": label,
                    "posture": event["posture"], "incident": event["incident"],
                })
        alerts = list(dict.fromkeys(journal + list(observed_alerts)))[-MAX_ALERTS:]
        return {
            "state": PHASES[state[7]] if state else "Unknown",
            "incident": str(state[5]) if state else "0",
            "alert": LEVELS[level] if level is not None else None,
            "pose": report[2] if report else None, "health": health, "day": day,
            "timeline": timeline[-200:][::-1],
            "alerts": [{"incident": incident, "level": label, "time": observed_alerts.get((incident, label))}
                       for incident, label in reversed(alerts)],
        }
