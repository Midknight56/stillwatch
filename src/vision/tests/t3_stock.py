# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Score the held out stock clips with the T3 vision code and save every report.

Each clip has no empty room picture, so the room background is the median of 15 frames
spread over the clip. There are no furniture zones. Labels: film/stock/labels.json.
"""

import argparse
import csv
import json
import os
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from t3_real import FPS, FRAME_FILTER, jpeg_frames, stamp_ms

POSTURES = {0: "unknown", 1: "standing", 2: "sitting", 3: "lying"}


def duration(path):
    import subprocess
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(path)], check=True, capture_output=True, text=True)
    return float(out.stdout)


def make_room(video, work):
    import numpy as np
    from PIL import Image
    length = duration(video)
    samples = []
    for k in range(15):
        frame, = jpeg_frames(video, FRAME_FILTER, seek=round(length * (k + 0.5) / 15, 3))
        with Image.open(BytesIO(frame)) as picture:
            samples.append(np.asarray(picture.convert("RGB")))
    Image.fromarray(np.median(samples, axis=0).astype(np.uint8)).save(work / "background.png")
    setup = work / "room.json"
    setup.write_text(json.dumps({"background": "background.png", "zones": {},
                                 "support_heights_m": {}}), encoding="utf-8")
    return setup


def score_clip(task):
    import pose_vision
    clip, video, out = task
    rows = []
    with TemporaryDirectory(prefix="stillwatch-stock-") as scratch:
        with pose_vision.PoseVision(make_room(video, Path(scratch))) as vision:
            for index, jpeg in enumerate(jpeg_frames(video, f"fps={FPS}:start_time=0:round=up,{FRAME_FILTER}")):
                stamp = stamp_ms(index)
                seen = vision.observe(jpeg, vision.room.size, stamp)
                pose_vision.pack_report(index + 1, stamp, seen)
                rows.append([stamp, POSTURES[seen.posture], int(seen.fall), seen.confidence]
                            + [round(value, 4) if value is not None else "" for point in seen.points
                               for value in (point if point is not None else (None, None))])
    with (out / f"{clip['id']}.csv").open("w", newline="", encoding="utf-8") as sink:
        writer = csv.writer(sink, lineterminator="\n")
        writer.writerow(["ms", "posture", "fall", "confidence"]
                        + [f"p{i}{axis}" for i in range(33) for axis in "xy"])
        writer.writerows(rows)
    reports = [row[0] for row in rows if row[2]]
    lying = sum(row[1] == "lying" for row in rows)
    found = sum(row[1] != "unknown" for row in rows)
    if clip["kind"] == "Fall":
        start, end = (value * 1000 for value in clip["fall"])
        verdict = "found" if any(start <= ms <= end + 1000 for ms in reports) else "missed"
    elif clip["kind"] == "ADL":
        verdict = "false alarm" if reports else "quiet"
    else:
        verdict = "alert" if reports else "no alert"
    return clip["id"], clip["kind"], verdict, reports, lying, found, len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clips", type=Path, help="folder with one folder per clip id, each holding clip.mp4")
    parser.add_argument("out", type=Path, help="folder for the per frame report files")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    labels = json.loads((Path(__file__).parents[3] / "film/stock/labels.json").read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)
    tasks = [(clip, args.clips / clip["id"] / "clip.mp4", args.out) for clip in labels["clips"]]
    from concurrent.futures import ProcessPoolExecutor
    print("T3 stock clips (held out). Room background: median of 15 frames. No furniture zones.")
    print(f"Sample rate: {FPS} frames per second, 640 pixels wide. Fall window: labelled start to end plus one second.")
    totals = {"found": 0, "Fall": 0, "false alarm": 0, "ADL": 0}
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for name, kind, verdict, reports, lying, found, frames in pool.map(score_clip, tasks):
            totals[kind] = totals.get(kind, 0) + 1
            totals[verdict] = totals.get(verdict, 0) + 1
            print(f"{name} {kind}: {verdict}; fall reports at ms {reports or 'none'}; "
                  f"body posture found {found}/{frames} frames, lying {lying}", flush=True)
    print(f"Stock falls found {totals['found']}/{totals['Fall']}, false alarms {totals['false alarm']}/{totals['ADL']}")


if __name__ == "__main__":
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    main()
