"""Run one pass over the clips and record the points and probe work time."""

import gzip
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from time import perf_counter

import mediapipe as mp
import numpy as np
from PIL import Image

from crops import background_box, crop_frame, label_box, map_points
from frames import decode


def pose_clip(mode, model, video, size, source):
    width, height = size
    predictions = []
    boxes = 0
    work = 0.0
    complexity = {"full": 1, "heavy": 2}[model]
    with mp.solutions.pose.Pose(model_complexity=complexity,
                                static_image_mode=(mode == "upscaled")) as pose:
        for count, image in enumerate(decode(video, size)):
            start = perf_counter()
            box = None
            frame = np.asarray(image)
            if mode == "labels":
                box = label_box(source[count])
            elif mode == "background":
                box = background_box(frame, source)
            elif mode == "upscaled":
                frame = np.asarray(image.resize((2 * width, 2 * height), Image.Resampling.BILINEAR))

            if mode in ("labels", "background") and box is None:
                points = None
            else:
                if box is not None:
                    boxes += 1
                    frame = crop_frame(frame, box)
                landmarks = pose.process(frame).pose_landmarks
                points = [[p.x, p.y] for p in landmarks.landmark] if landmarks else None
                if box is not None:
                    points = map_points(points, box, width, height)
            predictions.append(points)
            work += perf_counter() - start
    return predictions, boxes, work


def baseline(video, size, model, output):
    raw = output.with_suffix(".rgb.gz")
    with gzip.open(raw, "wb", compresslevel=0) as handle:
        for image in decode(video, size):
            handle.write(image.tobytes())
    try:
        command = [sys.executable, str(Path(__file__).with_name("pose_probe.py")), model,
                   f"{size[0]}x{size[1]}", str(raw), str(output)]
        start = perf_counter()
        subprocess.run(command, check=True)
        elapsed = perf_counter() - start
    finally:
        raw.unlink()
    return json.loads(output.read_text()), 0, elapsed


def main(mode, model, directory, output):
    manifest = json.loads((directory / "manifest.json").read_text())
    references = {}
    if mode == "background":
        for light in {clip["lighting"] for clip in manifest}:
            with Image.open(directory / f"{light}.jpg") as image:
                references[light] = np.asarray(image.convert("RGB"))
    with tarfile.open(output, "w:gz") as bundle:
        for clip in manifest:
            name = clip["name"]
            video = directory / f"{name}.avi"
            result = directory / f"{name}.json"
            size = tuple(clip["size"])
            source = None
            if mode == "labels":
                source = json.loads((directory / clip["labels"]).read_text())["joints_2d"]
            elif mode == "background":
                source = references[clip["lighting"]]
            if mode == "big" and model == "full":
                points, boxes, work = baseline(video, size, model, result)
            else:
                points, boxes, work = pose_clip(mode, model, video, size, source)
                result.write_text(json.dumps(points, allow_nan=False))
            if len(points) != clip["count"]:
                raise ValueError(f"{name}: got {len(points)} frames, expected {clip['count']}")
            bodies = sum(p is not None for p in points)
            print(f"CLIP {name} frames={len(points)} bodies={bodies} boxes={boxes} "
                  f"work_seconds={work:.6f}", flush=True)
            bundle.add(result, arcname=result.name)
            result.unlink()


if __name__ == "__main__":
    mode, model, directory, output = sys.argv[1:]
    main(mode, model, Path(directory), Path(output))
