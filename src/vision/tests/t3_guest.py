# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Feed rendered JPEGs through the camera slot, then score reports against labels."""

from collections import Counter
import json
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


def clip_reports(jpegs, size, fps, light):
    from pose_vision import PoseVision, pack_report

    results = []
    with PoseVision(room_config(light)) as vision:
        for seq, jpeg in enumerate(jpegs, 1):
            stamp = (seq - 1) * 1000 // fps
            observed = vision.observe(jpeg, size, stamp)
            results.append(decode_report(pack_report(seq, stamp, observed), seq, stamp))
    return results


def score(clip, labels, result, totals):
    assert len(result) == labels["frame_count"], clip["name"]
    events = labels["fall_events"]
    falls = [index for index, (_, fall, _, _) in enumerate(result) if fall]
    windows = [(e["start_frame"], e["lying_still_from_frame"] + labels["fps"])
               for e in events]
    found = sum(any(start <= index <= end for index in falls) for start, end in windows)
    false = sum(not any(start <= index <= end for start, end in windows) for index in falls)
    totals.update(events=len(events), found=found, false=false)
    totals["nonfall_clips"] += not events
    totals["frames"] += len(result)
    bodies = sum(points > 0 for _, _, _, points in result)
    unknown = sum(posture == sw.UNKNOWN for posture, _, _, _ in result)
    totals.update(body_frames=bodies, unknown=unknown)
    clip_counts = Counter()
    for span in labels["ranges"]:
        start, end = span["start_frame"], span["end_frame"]
        # Label boundaries simplify motion. Score the settled middle of each span.
        if start:
            start += 8
        if end < len(result) - 1:
            end -= 8
        for posture, _, obj, _ in result[start:end + 1]:
            fields = [span["posture"]]
            if span["posture"] == "LYING" and span["zone"] in ("BED", "SOFA"):
                fields.append("QUIET_" + span["zone"])
            for field in fields:
                clip_counts[field] += 1
                clip_counts[field + "_right"] += posture == POSTURES[span["posture"]]
            field = "CUP" if span["object_use"] == "CUP" else "NO_OBJECT"
            clip_counts[field] += 1
            clip_counts[field + "_right"] += obj == (sw.CUP if field == "CUP" else sw.NO_OBJECT)
    totals.update(clip_counts)
    fields = ("STANDING", "SITTING", "LYING", "QUIET_BED", "QUIET_SOFA", "CUP", "NO_OBJECT")
    scores = " ".join(f"{f}={clip_counts[f + '_right']}/{clip_counts[f]}"
                      for f in fields if clip_counts[f])
    print(f"{clip['name']} body={bodies}/{len(result)} unknown={unknown} "
          f"falls={found}/{len(events)} false={false} {scores}")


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

    totals = Counter()
    for clip in json.loads(Path("index.json").read_text())["clips"]:
        labels = json.loads(Path(clip["labels"]).read_text())
        video = Path(clip["video"]).name
        results = clip_reports(frames(Path(video)), (labels["width"], labels["height"]),
                               labels["fps"], clip["lighting"])
        score(clip, labels, results, totals)

    print(f"T3 bodies={totals['body_frames']}/{totals['frames']} unknown={totals['unknown']} "
          f"falls={totals['found']}/{totals['events']} false={totals['false']} "
          f"nonfall_clips={totals['nonfall_clips']}")
    limits = {"STANDING": 80, "SITTING": 80, "LYING": 80,
              "QUIET_BED": 80, "QUIET_SOFA": 80, "CUP": 80, "NO_OBJECT": 95}
    misses = []
    for field, minimum in limits.items():
        count, right = totals[field], totals[field + "_right"]
        print(f"T3 {field}={right}/{count} minimum={minimum}%")
        if not count or right * 100 < count * minimum:
            misses.append(field)
    if totals["events"] == 0 or totals["found"] != totals["events"]:
        misses.append("fall events")
    if totals["false"] or totals["nonfall_clips"] == 0:
        misses.append("false alarms")
    if misses:
        raise SystemExit("T3 did not pass: " + ", ".join(misses))
    print("T3 passed")


if __name__ == "__main__":
    main()
