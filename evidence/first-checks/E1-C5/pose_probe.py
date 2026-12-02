"""The C1 raw frame probe with point export in place of speed measurement."""

import gzip
import json
import sys

import mediapipe as mp
import numpy as np


def main(model, size, frame_file, output):
    width, height = map(int, size.split("x"))
    with gzip.open(frame_file, "rb") as handle:
        pixels = np.frombuffer(handle.read(), dtype=np.uint8)
    frames = pixels.reshape(-1, height, width, 3)
    complexity = {"full": 1, "lite": 0}[model]
    predictions = []
    with mp.solutions.pose.Pose(model_complexity=complexity) as pose:
        for frame in frames:
            result = pose.process(frame)
            points = result.pose_landmarks
            predictions.append([[p.x, p.y] for p in points.landmark] if points else None)

    with open(output, "w") as handle:
        json.dump(predictions, handle, allow_nan=False)
    print(f"POSE frames={len(frames)} bodies={sum(p is not None for p in predictions)}")


if __name__ == "__main__":
    main(*sys.argv[1:])
