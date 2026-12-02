import sys
from time import perf_counter

import mediapipe as mp
import numpy as np


def main(model, size, frame_file):
    width, height = map(int, size.split("x"))
    pixels = np.fromfile(frame_file, dtype=np.uint8)
    frames = pixels.reshape(100, height, width, 3)
    complexity = {"full": 1, "lite": 0}[model]
    bodies = 0
    with mp.solutions.pose.Pose(model_complexity=complexity) as pose:
        start = perf_counter()
        for frame in frames:
            result = pose.process(frame)
            bodies += bool(result.pose_landmarks and len(result.pose_landmarks.landmark) == 33)
        elapsed = perf_counter() - start

    print(f"POSE {model} {size} frames={len(frames)} bodies={bodies} "
          f"fps={len(frames) / elapsed:.6f} seconds={elapsed:.3f}")


if __name__ == "__main__":
    main(*sys.argv[1:])
