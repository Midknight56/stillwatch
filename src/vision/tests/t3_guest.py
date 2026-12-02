# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Feed rendered JPEGs through the camera slot, then score reports against labels."""

from collections import Counter
import json
from math import acos, degrees
import os
from pathlib import Path
import select
import struct
import subprocess
import sys
import time

import sw_msgs as sw


POSTURES = {"STANDING": sw.STANDING, "SITTING": sw.SITTING, "LYING": sw.LYING}
REPORT_PIPE = "vision-reports"


def chunks(data):
    offset = 0
    while offset < len(data):
        tag, size = struct.unpack_from("<4sI", data, offset)
        start = offset + 8
        end = start + size
        assert end <= len(data), "truncated test video"
        yield tag, data[start:end]
        offset = end + size % 2


def frames(video):
    (riff,) = chunks(video.read_bytes())
    assert riff[0] == b"RIFF" and riff[1][:4] == b"AVI "
    (stream,) = (data[4:] for tag, data in chunks(riff[1][4:])
                 if tag == b"LIST" and data[:4] == b"movi")
    for tag, jpeg in chunks(stream):
        assert tag == b"00dc" and jpeg.startswith(b"\xff\xd8")
        yield jpeg


def read_report(fd, vision, writer, seq):
    for _ in range(80):
        if select.select([fd], [], [], 0.25)[0]:
            return os.read(fd, sw.REPORT_RECORD.size)
        if vision.poll() is not None or writer.poll() is not None:
            break
    raise AssertionError(f"report {seq} missing, vision exit={vision.poll()}, replay exit={writer.poll()}")


def decode_report(record, seq, stamp):
    report = sw.REPORT_RECORD.unpack(record)
    assert report[:5] == (sw.REPORT_RECORD.size, sw.REPORT, sw.VERSION, seq, stamp)
    posture, fall, obj, confidence, *points = report[5:]
    assert 0 <= posture <= sw.LYING and fall in (0, 1) and 0 <= obj <= sw.BOOK
    assert 0 <= confidence <= 100
    assert all((x == y == sw.MISSING_POINT) or (0 <= x <= 1000 and 0 <= y <= 1000)
               for x, y in zip(points[::2], points[1::2]))
    if posture == sw.UNKNOWN:
        assert fall == 0 and obj == sw.NO_OBJECT and confidence < 60
    return posture, fall, obj, sum(x != sw.MISSING_POINT for x in points[::2])


def room_config(light):
    config = json.loads(Path("room.json").read_text())
    config["background"] = f"{light}.jpg"
    path = Path("room-local.json")
    path.write_text(json.dumps(config))
    return path


def slot_reports(jpegs, size, fps):
    config = room_config("day")
    report_fd = os.open(REPORT_PIPE, os.O_RDWR)
    vision = subprocess.Popen([sys.executable, "-Bu", "sw-vision.py", "--config", str(config),
                               "--report-device", REPORT_PIPE])
    writer = None
    try:
        writer = subprocess.Popen(["./replay"], stdin=subprocess.PIPE)
        start = time.monotonic_ns() // 1_000_000
        output = []
        for seq, jpeg in enumerate(jpegs, 1):
            stamp = start + (seq - 1) * 1000 // fps
            note = sw.FRAME_RECORD.pack(sw.FRAME_RECORD.size, sw.FRAME, sw.VERSION,
                                        seq, stamp, len(jpeg), *size)
            writer.stdin.write(note + jpeg)
            writer.stdin.flush()
            output.append(decode_report(read_report(report_fd, vision, writer, seq), seq, stamp))
        writer.stdin.close()
        assert writer.wait(timeout=5) == 0
        assert vision.wait(timeout=5) == 0
        assert not select.select([report_fd], [], [], 0)[0], "extra report"
        return output
    finally:
        for process in (writer, vision):
            if process is not None and process.poll() is None:
                process.kill()
                process.wait()
        os.close(report_fd)


def clip_reports(jpegs, size, fps, light, name, labels):
    import pose_vision

    classify = pose_vision.classify_pose
    if name.endswith("_day") and os.getenv("SW_T3_DIAG") == "1":
        frame = 0

        def trace(points, landmarks, world, room):
            result = classify(points, landmarks, world, room)
            print_geometry(name, frame, labels, points, landmarks, world, room.up, result)
            return result

        pose_vision.classify_pose = trace

    results = []
    try:
        with pose_vision.PoseVision(room_config(light)) as vision:
            update = vision.falls.update
            zone = None

            def record_zone(posture, contact, center, stamp):
                nonlocal zone
                zone = contact
                return update(posture, contact, center, stamp)

            vision.falls.update = record_zone
            for frame, jpeg in enumerate(jpegs):
                stamp = frame * 1000 // fps
                observed = vision.observe(jpeg, size, stamp)
                record = pose_vision.pack_report(frame + 1, stamp, observed)
                results.append((*decode_report(record, frame + 1, stamp), zone))
    finally:
        pose_vision.classify_pose = classify
    return results


def print_geometry(name, frame, labels, points, landmarks, world, up, result):
    import numpy as np
    from pose_vision import HIPS, LEGS, SHOULDERS, direction

    def angle(first, second):
        first, second = direction(first), direction(second)
        return round(degrees(acos(np.clip(np.dot(first, second), -1, 1)))) if (
            first is not None and second is not None) else None

    xyz = np.array([(point.x, point.y, point.z) for point in world])
    torso = xyz[list(SHOULDERS)].mean(axis=0) - xyz[list(HIPS)].mean(axis=0)
    hips = [angle(torso, xyz[knee] - xyz[hip]) for hip, knee, _ in LEGS]
    knees = [angle(xyz[hip] - xyz[knee], xyz[ankle] - xyz[knee]) for hip, knee, ankle in LEGS]
    height = [round(float(np.dot(xyz[hip] - xyz[ankle], up)) + 0.07, 2)
              if points[ankle] is not None else None for hip, _, ankle in LEGS]
    span = next(s for s in labels["ranges"] if s["start_frame"] <= frame <= s["end_frame"])
    keep = (0, *SHOULDERS, *HIPS, 25, 26, 27, 28, 15, 16)
    print("GEOMETRY", json.dumps({
        "clip": name, "frame": frame, "label": span["posture"], "out": result[0],
        "hip": hips, "knee": knees, "hip_above_floor_m": height, "torso": angle(torso, up),
        "points": [points[i] for i in keep],
        "visibility": [round(landmarks[i].visibility, 2) for i in keep],
    }, separators=(",", ":")))


def score(clip, labels, result, totals):
    assert len(result) == labels["frame_count"], clip["name"]
    events = labels["fall_events"]
    falls = [index for index, (_, fall, _, _, _) in enumerate(result) if fall]
    windows = [(e["start_frame"], e["lying_still_from_frame"] + labels["fps"])
               for e in events]
    found = sum(any(start <= index <= end for index in falls) for start, end in windows)
    false = len(falls) - found
    totals.update(events=len(events), found=found, false=false)
    totals["nonfall_clips"] += not events
    totals["frames"] += len(result)
    bodies = sum(points > 0 for _, _, _, points, _ in result)
    unknown = sum(posture == sw.UNKNOWN for posture, _, _, _, _ in result)
    totals.update(body_frames=bodies, unknown=unknown)
    clip_counts = Counter()
    for span in labels["ranges"]:
        start, end = span["start_frame"], span["end_frame"]
        # Label boundaries simplify motion. Score the settled middle of each span.
        if start:
            start += 8
        if end < len(result) - 1:
            end -= 8
        for posture, fall, obj, _, zone in result[start:end + 1]:
            field = span["posture"]
            clip_counts[field] += 1
            clip_counts[field + "_right"] += posture == POSTURES[field]
            if span["posture"] == "LYING" and span["zone"] in ("BED", "SOFA"):
                field = "QUIET_" + span["zone"]
                clip_counts[field] += 1
                clip_counts[field + "_right"] += posture == sw.LYING and zone == span["zone"] and not fall
            field = "CUP" if span["object_use"] == "CUP" else "NO_OBJECT"
            clip_counts[field] += 1
            clip_counts[field + "_right"] += obj == (sw.CUP if field == "CUP" else sw.NO_OBJECT)
    totals.update(clip_counts)
    fields = ("STANDING", "SITTING", "LYING", "QUIET_BED", "QUIET_SOFA", "CUP", "NO_OBJECT")
    scores = " ".join(f"{f}={clip_counts[f + '_right']}/{clip_counts[f]}"
                      for f in fields if clip_counts[f])
    print(f"{clip['name']} body={bodies}/{len(result)} unknown={unknown} "
          f"falls={found}/{len(events)} false={false} {scores}")


def summary(name, totals):
    print(f"{name} bodies={totals['body_frames']}/{totals['frames']} unknown={totals['unknown']} "
          f"falls={totals['found']}/{totals['events']} false={totals['false']} "
          f"nonfall_clips={totals['nonfall_clips']}")
    limits = {"STANDING": 80, "SITTING": 80, "LYING": 80,
              "QUIET_BED": 80, "QUIET_SOFA": 80, "CUP": 80, "NO_OBJECT": 95}
    misses = []
    for field, minimum in limits.items():
        count, right = totals[field], totals[field + "_right"]
        print(f"{name} {field}={right}/{count} minimum={minimum}%")
        if not count or right * 100 < count * minimum:
            misses.append(field)
    if totals["events"] == 0 or totals["found"] != totals["events"]:
        misses.append("fall events")
    if totals["false"] or totals["nonfall_clips"] == 0:
        misses.append("false alarms")
    return misses


def main():
    Path(sw.FRAME_FIFO).parent.mkdir(mode=0o700)
    os.mkfifo(sw.FRAME_FIFO, 0o600)
    os.mkfifo(REPORT_PIPE, 0o600)
    stand = next(frames(Path("stand_day.avi")))
    empty = Path("day.jpg").read_bytes()
    standing, blank, broken = slot_reports([stand, empty, b"invalid JPEG"], (640, 480), 15)
    assert standing[0] == sw.STANDING and standing[3] >= 10, (
        f"standing first frame: posture={standing[0]} body points={standing[3]}")
    print(f"Standing first frame: {standing[3]} valid points, posture STANDING")
    assert blank == broken == (sw.UNKNOWN, 0, sw.NO_OBJECT, 0)
    print("Empty room and invalid picture: UNKNOWN")

    clips = json.loads(Path("index.json").read_text())["clips"]
    day = [clip for clip in clips if clip["name"].endswith("_day")]
    held = [clip for clip in clips if not clip["name"].endswith("_day")]
    groups = [("Day clips", day)]
    if sys.argv[1:] != ["--day-only"]:
        groups.append(("Held out clips", held))
    totals = Counter()
    for name, group in groups:
        print(f"\n{name}")
        group_totals = Counter()
        for clip in group:
            labels = json.loads(Path(clip["labels"]).read_text())
            video = Path(clip["video"]).name
            results = clip_reports(frames(Path(video)), (labels["width"], labels["height"]),
                                   labels["fps"], clip["lighting"], clip["name"], labels)
            score(clip, labels, results, group_totals)
        summary(name, group_totals)
        totals.update(group_totals)
    if len(groups) == 1:
        return
    print()
    misses = summary("T3", totals)
    if misses:
        raise SystemExit("T3 did not pass: " + ", ".join(misses))
    print("T3 passed")


if __name__ == "__main__":
    main()
