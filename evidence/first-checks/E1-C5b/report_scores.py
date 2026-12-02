"""Report the existing C5 gate for every clip in each pass."""

import json
from pathlib import Path
from statistics import mean
import sys

from score import JOINTS, fmt, score_clip


def main(labels_dir, points_dir):
    index = json.loads((labels_dir / "index.json").read_text())
    if tuple(index["joints"]) != JOINTS:
        raise ValueError("Clip index has a different joint order")
    scores = []
    print("| Clip | Found % | Error % | Gate |")
    print("| --- | ---: | ---: | --- |")
    for clip in index["clips"]:
        name = clip["name"]
        labels = json.loads((labels_dir / clip["labels"]).read_text())
        points = json.loads((points_dir / f"{name}.json").read_text())
        score = score_clip(labels["joints_2d"], points, labels["width"], labels["height"])
        scores.append(score)
        gate = "PASS" if score.passed else "FAIL"
        print(f"| `{name}` | {fmt(score.detection_pct)} | {fmt(score.mean_pct)} | {gate} |")
    errors = [score.mean_pct for score in scores if score.mean_pct is not None]
    print()
    print(f"SCORED clips={len(scores)} frames={sum(x.total for x in scores)} "
          f"in_view={sum(x.in_view for x in scores)} found={sum(x.found for x in scores)} "
          f"passed={sum(x.passed for x in scores)} mean_clip_error={fmt(mean(errors) if errors else None)}")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
