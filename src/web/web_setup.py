# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Read and save local setup without serving camera reference files."""

import json
import os
import re
import tempfile


ZONES = ("FLOOR", "BED", "SOFA", "CHAIR")
CONTACTS = ("family", "emergency", "email")
DEFAULT_WAITS = {"pose": 10, "answer": 15, "family": 60}
HOURS = ("start", "end")
CLOCK = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")


def save_json(path, data, mode=0o600):
    fd, name = tempfile.mkstemp(prefix=".stillwatch.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as target:
            os.fchmod(target.fileno(), mode)
            json.dump(data, target, ensure_ascii=True, separators=(",", ":"))
            target.write("\n")
            target.flush()
            os.fsync(target.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def read_room(path):
    try:
        with path.open(encoding="utf-8") as source:
            room = json.load(source)
    except FileNotFoundError:
        return {}
    if not isinstance(room, dict):
        raise ValueError("Invalid room file")
    return room


def read_setup(room):
    settings = room.get("stillwatch_web", {})
    if not isinstance(settings, dict):
        raise ValueError("Invalid room setup")
    return validate({
        "zones": room.get("zones", {}),
        "contacts": settings.get("contacts", dict.fromkeys(CONTACTS, "")),
        "quiet_hours": settings.get("quiet_hours", dict.fromkeys(HOURS, "")),
        "waits": settings.get("waits", DEFAULT_WAITS),
    })


def fields(value, names):
    if not isinstance(value, dict) or value.keys() != set(names):
        raise ValueError("Invalid setup fields")
    return value


def valid_point(point):
    return (isinstance(point, list) and len(point) == 2 and
            all(type(v) in (int, float) and 0 <= v <= 1 for v in point))


def valid_polygon(points):
    if not isinstance(points, list) or not 3 <= len(points) <= 24 or not all(map(valid_point, points)):
        return False
    if len(set(map(tuple, points))) != len(points):
        return False
    area_twice = sum(x1 * y2 - y1 * x2 for (x1, y1), (x2, y2) in
                     zip(points, points[1:] + points[:1]))
    return abs(area_twice) > 0.000001


def validate(data):
    fields(data, ("zones", "contacts", "quiet_hours", "waits"))
    zones = data["zones"]
    if not isinstance(zones, dict) or zones.keys() - set(ZONES):
        raise ValueError("Invalid room zone")
    for polygons in zones.values():
        if not isinstance(polygons, list) or len(polygons) > 8 or not all(map(valid_polygon, polygons)):
            raise ValueError("Use three or more distinct corners for each zone")

    contacts = fields(data["contacts"], CONTACTS)
    for label, value in contacts.items():
        limit = 254 if label == "email" else 80
        if (not isinstance(value, str) or len(value) > limit or
                any(not character.isprintable() for character in value)):
            raise ValueError("Invalid contact")
        contacts[label] = value.strip()
    email = contacts["email"]
    if email and not re.fullmatch(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+", email):
        raise ValueError("Enter a valid emergency email")

    hours = fields(data["quiet_hours"], HOURS)
    start, end = hours["start"], hours["end"]
    if (start, end) != ("", "") and (
            not all(isinstance(hour, str) and CLOCK.fullmatch(hour) for hour in (start, end))
            or start == end):
        raise ValueError("Set two different quiet hours or leave both blank")
    for seconds in fields(data["waits"], DEFAULT_WAITS).values():
        if type(seconds) is not int or not 1 <= seconds <= 3600:
            raise ValueError("Waits must be from 1 to 3600 seconds")
    return data


def store_setup(path, data):
    data = validate(data)
    room = read_room(path)
    room["zones"] = data["zones"]
    room["stillwatch_web"] = {name: data[name] for name in ("contacts", "quiet_hours", "waits")}
    save_json(path, room, 0o640 if path.exists() and path.stat().st_mode & 0o040 else 0o600)
