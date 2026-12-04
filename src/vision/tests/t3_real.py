# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Score the GMDCSA24 videos with the T3 vision and report code."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from importlib.metadata import version
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory


FPS = 15
FRAME_FILTER = "scale=640:-2:flags=area"
FALL = re.compile(r"\bFall(?:ing)?\s*(?:\([^\[;]*\s*)?\[([^\]]*)\]", re.I)
POSTURE = re.compile(r"\b(Standing|Walking|Sitting|Sleeping)\s*\[([^\[\]]*)\]", re.I)
STANCE = {"standing": "standing", "walking": "standing", "sitting": "sitting",
          "sleeping": "lying"}
NUMBER = r"\d+(?:\.\d+)?"
SPAN = re.compile(rf"\s*({NUMBER})(?:\s+to\s+|\s+)({NUMBER})\s*")
HIDDEN = re.compile(r"not visible|hidden|not fully in the frame|only .+? is visible", re.I)
FIELDS = ("subject", "kind", "clip", "room", "dim", "hidden", "labelled", "fall_spans_ms",
          "reports_ms", "hit", "false_alarm", "standing", "sitting", "lying", "unknown", "frames",
          "posture_right", "posture_labelled")


@dataclass(frozen=True)
class Clip:
    subject: str
    kind: str
    video: Path
    spans: tuple
    postures: tuple
    dim: bool
    hidden: bool


@dataclass(frozen=True)
class ClipScore:
    hit: bool
    false_alarm: bool


def fall_spans(classes):
    spans = []
    for entry in FALL.findall(classes):
        match = SPAN.fullmatch(entry)
        if not match:
            raise ValueError(f"unreadable fall span: {entry}")
        start, end = (int(Decimal(value) * 1000) for value in match.groups())
        if start > end:
            raise ValueError(f"backwards fall span: {entry}")
        spans.append((start, end))
    return tuple(spans)


def posture_spans(classes):
    spans = []
    for name, entries in POSTURE.findall(classes):
        for entry in entries.split(";"):
            match = SPAN.fullmatch(entry)
            if match:
                start, end = (int(Decimal(value) * 1000) for value in match.groups())
                if start <= end:
                    spans.append((start, end, STANCE[name.casefold()]))
    return tuple(spans)


def posture_at(spans, falls, stamp):
    if any(start <= stamp <= end for start, end in falls):
        return None
    stances = {posture for start, end, posture in spans if start <= stamp <= end}
    return stances.pop() if len(stances) == 1 else None


def stamp_ms(frame):
    return frame * 1000 // FPS


def clip_score(kind, spans, reports):
    hit = kind == "Fall" and any(start <= stamp <= end + 1000
                                 for start, end in spans for stamp in reports)
    return ClipScore(hit, kind == "ADL" and bool(reports))


def read_clips(root):
    clips = []
    for subject in sorted(root.glob("Subject *")):
        for kind in ("ADL", "Fall"):
            assets = {path.name: path for path in (subject / kind).glob("*.mp4")}
            names = set()
            with (subject / f"{kind}.csv").open(encoding="utf-8-sig", newline="") as source:
                for raw in csv.DictReader(source, skipinitialspace=True):
                    row = {key.strip(): value.strip() for key, value in raw.items()}
                    name = row["File Name"]
                    if name in names or name not in assets:
                        raise ValueError(f"video inventory mismatch: {subject.name}/{kind}/{name}")
                    names.add(name)
                    light = row["Time of Recording"].casefold()
                    spans = fall_spans(row["Classes"]) if kind == "Fall" else ()
                    clips.append(Clip(subject.name, kind, assets[name], spans,
                                      posture_spans(row["Classes"]),
                                      "night" in light or " off" in light,
                                      bool(HIDDEN.search(row["Description"]))))
            if names != assets.keys() or not names:
                raise ValueError(f"video inventory mismatch: {subject.name}/{kind}")
    if not clips:
        raise ValueError(f"no subject folders at {root}")
    return clips


def summarize(rows):
    totals = Counter()
    for row in rows:
        totals.update(falls=row["kind"] == "Fall", daily=row["kind"] == "ADL",
                      found=row["hit"], false=row["false_alarm"], unknown=row["unknown"],
                      frames=row["frames"], unlabelled=not row["labelled"])
    return tuple(int(totals[key]) for key in
                 ("found", "falls", "false", "daily", "unknown", "frames", "unlabelled"))


def show_summary(name, rows):
    found, falls, alarms, daily, unknown, frames, unlabelled = summarize(rows)
    right = sum(row["posture_right"] for row in rows)
    labelled = sum(row["posture_labelled"] for row in rows)
    print(f"{name}: falls={found}/{falls} false={alarms}/{daily} "
          f"unknown={unknown}/{frames} posture={right}/{labelled} unscored_fall_labels={unlabelled}")


def jpeg_frames(path, filters, seek=None):
    command = ["ffmpeg", "-nostdin", "-v", "error", "-threads", "1"]
    if seek is not None:
        command += ["-ss", str(seek)]
    command += ["-i", str(path), "-map", "0:v:0", "-an", "-sn", "-dn"]
    if filters:
        command += ["-filter_threads", "1", "-vf", filters]
    if seek is not None:
        command += ["-frames:v", "1"]
    command += ["-threads", "1", "-c:v", "mjpeg", "-q:v", "2", "-f", "image2pipe", "-"]
    data = subprocess.run(command, check=True, stdout=subprocess.PIPE).stdout
    start = 0
    while start < len(data):
        end = data.find(b"\xff\xd9", start)
        if data[start:start + 2] != b"\xff\xd8" or end == -1:
            raise ValueError(f"invalid sampled frame in {path.name}")
        yield data[start:end + 2]
        start = end + 2


def make_room(root, work, room, config):
    import numpy as np
    from PIL import Image

    path = work / room
    path.mkdir()
    background = path / "background.png"
    samples = []
    sources = config.get("empty") or config["estimate"]
    for clip, at in sources:
        frames = list(jpeg_frames(root / f"Subject {config['subject']}" / clip,
                                 FRAME_FILTER, seek=at))
        if len(frames) != 1:
            raise ValueError(f"missing room reference frame: {clip} at {at}")
        with Image.open(BytesIO(frames[0])) as picture:
            samples.append(np.asarray(picture.convert("RGB")))
    if config.get("empty"):
        if len(samples) != 1:
            raise ValueError(f"{room} needs one confirmed empty image")
        frame = samples[0]
    else:
        # Combine clear parts of several frames when no empty image was found.
        height = samples[0].shape[0]
        bands = [np.median([image[y:y + 48] for image in samples], axis=0).astype(np.uint8)
                 for y in range(0, height, 48)]
        frame = np.concatenate(bands)
    Image.fromarray(frame).save(background)
    setup = path / "room.json"
    setup.write_text(json.dumps({
        "background": background.name,
        "zones": config["zones"],
        "support_heights_m": {},
    }), encoding="utf-8")
    return setup


def room_assignments(calibrations, clips):
    assigned = {}
    for room, config in calibrations.items():
        for kind, numbers in config["clips"].items():
            for number in numbers:
                key = (f"Subject {config['subject']}", kind, f"{number:02d}.mp4")
                if key in assigned:
                    raise ValueError(f"room assigned twice: {key}")
                assigned[key] = room
    inventory = {(clip.subject, clip.kind, clip.video.name) for clip in clips}
    if assigned.keys() != inventory:
        raise ValueError(f"room assignments differ from video inventory: "
                         f"{sorted(assigned.keys() ^ inventory)}")
    return assigned


def observe_clip(task):
    import pose_vision
    from t3_guest import decode_report
    import sw_msgs as sw

    clip, room, setup = task
    posture_name = {sw.STANDING: "standing", sw.SITTING: "sitting", sw.LYING: "lying"}
    posture_counts = Counter()
    right = labelled = 0
    reports = []
    with pose_vision.PoseVision(setup) as vision:
        jpegs = jpeg_frames(clip.video, f"fps={FPS}:start_time=0:round=up,{FRAME_FILTER}")
        for index, jpeg in enumerate(jpegs):
            stamp = stamp_ms(index)
            observation = vision.observe(jpeg, vision.room.size, stamp)
            record = pose_vision.pack_report(index + 1, stamp, observation)
            posture, fall, _, _ = decode_report(record, index + 1, stamp)
            posture_counts[posture] += 1
            expected = posture_at(clip.postures, clip.spans, stamp)
            if expected is not None:
                labelled += 1
                right += posture_name.get(posture) == expected
            if fall:
                reports.append(stamp)
    if not posture_counts:
        raise ValueError(f"no sampled frames: {clip.video}")
    score = clip_score(clip.kind, clip.spans, reports)
    return {
        "subject": clip.subject, "kind": clip.kind, "clip": clip.video.name, "room": room,
        "dim": clip.dim, "hidden": clip.hidden, "labelled": clip.kind == "ADL" or bool(clip.spans),
        "fall_spans_ms": ";".join(f"{start}:{end}" for start, end in clip.spans),
        "reports_ms": ";".join(map(str, reports)), "hit": score.hit, "false_alarm": score.false_alarm,
        "standing": posture_counts[sw.STANDING], "sitting": posture_counts[sw.SITTING],
        "lying": posture_counts[sw.LYING], "unknown": posture_counts[sw.UNKNOWN],
        "frames": posture_counts.total(), "posture_right": right, "posture_labelled": labelled,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("results", type=Path, help="path for the per clip CSV")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--subjects", default="", help="comma list of subject numbers, such as 3,4")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs needs a positive integer")
    calibration_path = Path(__file__).with_name("t3-real-rooms.json")
    calibration_text = calibration_path.read_text(encoding="utf-8")
    calibrations = json.loads(calibration_text)
    clips = read_clips(args.dataset)
    assignments = room_assignments(calibrations, clips)
    if args.subjects:
        # Score one fixed set from real-split.md, such as the held out subjects.
        chosen = {f"Subject {number.strip()}" for number in args.subjects.split(",")}
        clips = [clip for clip in clips if clip.subject in chosen]
        calibrations = {room: config for room, config in calibrations.items()
                        if f"Subject {config['subject']}" in chosen}
        if not clips:
            parser.error("--subjects matched no clips")

    print("T3 real clips")
    print("Source: GMDCSA24, MIT licence")
    print("https://github.com/ekramalam/GMDCSA24-A-Dataset-for-Human-Fall-Detection-in-Videos")
    print(f"Sample rate: {FPS} frames per second. Pose and report code: same as T3.")
    print(f"Runtime: Ubuntu host with MediaPipe {version('mediapipe')} and the Full pose model.")
    print("Frames are 640 pixels wide with the source aspect ratio.")
    print("This run checks saved clips outside the target guest.")
    print(f"Room setup SHA256: {sha256(calibration_text.encode('utf-8')).hexdigest()}")
    print("Fall window: labelled start through labelled end plus one second, inclusive.")
    print("Dim light: Night or lights off in the source. Partly hidden: source description.")
    print("Posture counts clear standing, walking, sitting and sleeping labels outside fall spans.")
    print("Walking counts as standing. Sleeping counts as lying. Unknown counts as incorrect.")
    print("Missing, invalid and conflicting posture labels are skipped. There are no object settings.")
    print("Camera pitch defaults to zero. Furniture zones are estimates from the room views.")
    print("A fall clip without a time span stays in the total and has no hit assigned.")
    print()

    with TemporaryDirectory(prefix="stillwatch-real-") as scratch:
        setups = {}
        for room, config in calibrations.items():
            setups[room] = make_room(args.dataset, Path(scratch), room, config)
            subject = config["subject"]
            if config.get("empty"):
                (source, at), = config["empty"]
                print(f"Subject {subject} {room}: empty frame from {source} at {at} s")
            else:
                print(f"Subject {subject} {room}: no empty frame found. "
                      f"Background estimated from {len(config['estimate'])} samples.")
        tasks = []
        for clip in clips:
            room = assignments[(clip.subject, clip.kind, clip.video.name)]
            tasks.append((clip, room, setups[room]))
        print(flush=True)
        rows = []
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            for row in pool.map(observe_clip, tasks):
                rows.append(row)
                print(f"{row['subject']}/{row['kind']}/{row['clip']} {row['room']} "
                      f"dim={int(row['dim'])} hidden={int(row['hidden'])} "
                      f"labelled={int(row['labelled'])} hit={int(row['hit'])} "
                      f"false={int(row['false_alarm'])} unknown={row['unknown']}/{row['frames']} "
                      f"posture={row['posture_right']}/{row['posture_labelled']} "
                      f"reports_ms={row['reports_ms'] or 'none'}", flush=True)

    with args.results.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print()
    for subject in sorted({clip.subject for clip in clips}):
        group = [row for row in rows if row["subject"] == subject]
        show_summary(subject, group)
        show_summary(f"{subject} dim light", [row for row in group if row["dim"]])
        show_summary(f"{subject} partly hidden", [row for row in group if row["hidden"]])
    show_summary("Overall", rows)
    show_summary("Dim light", [row for row in rows if row["dim"]])
    show_summary("Partly hidden", [row for row in rows if row["hidden"]])
    print(f"T3 real scored {len(rows)} videos")


if __name__ == "__main__":
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    main()
