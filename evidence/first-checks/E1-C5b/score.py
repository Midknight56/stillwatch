from dataclasses import dataclass
import json
from math import dist, isfinite
from pathlib import Path
from statistics import mean
import sys


LANDMARKS = (0, 2, 5, 7, 8, *range(11, 17), *range(23, 29))
JOINTS = ("nose", "left_eye", "right_eye", "left_ear", "right_ear",
          "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
          "left_wrist", "right_wrist", "left_hip", "right_hip",
          "left_knee", "right_knee", "left_ankle", "right_ankle")
BODY_EDGES = ((11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
              (11, 23), (12, 24), (23, 24), (23, 25), (25, 27),
              (24, 26), (26, 28))
EXAMPLES = {"walk_day": "standing", "sip_evening": "sitting",
            "lie_bed_day": "bed", "fall_forward": "floor"}


@dataclass
class ClipScore:
    total: int
    in_view: int
    found: int
    mean_px: float | None
    mean_pct: float | None
    worst: list
    joints: dict

    @property
    def detection_pct(self):
        return 100 * self.found / self.in_view if self.in_view else None

    @property
    def passed(self):
        return bool(self.in_view and self.found * 10 >= self.in_view * 9
                    and self.mean_pct is not None and self.mean_pct < 10)


def body_height(joints):
    shoulder_center = tuple(mean(axis) for axis in zip(joints[5][:2], joints[6][:2]))
    head = dist(joints[0][:2], shoulder_center)
    return head + mean(
        sum(dist(joints[a][:2], joints[b][:2]) for a, b in zip(chain, chain[1:]))
        for chain in ((5, 11, 13, 15), (6, 12, 14, 16))
    )


def score_clip(labels, predictions, width, height):
    distances = []
    relative = []
    worst = []
    by_joint = {name: [] for name in JOINTS[5:]}
    in_view = found = 0
    for frame, (joints, points) in enumerate(zip(labels, predictions, strict=True)):
        if len(joints) != len(JOINTS):
            raise ValueError(f"Frame {frame}: Expected 17 labels")
        if points is not None and (len(points) != 33 or any(
                len(point) != 2 or not all(map(isfinite, point)) for point in points)):
            raise ValueError(f"Frame {frame}: Expected 33 finite x,y points")
        if not any(visibility == 2 for _, _, visibility in joints):
            continue
        in_view += 1
        if points is None:
            worst.append((frame, None))
            continue
        found += 1
        scale = body_height(joints)
        if scale <= 0:
            raise ValueError(f"Frame {frame}: Invalid labelled body height")
        frame_errors = []
        for name, index, (x, y, visibility) in zip(JOINTS[5:], LANDMARKS[5:], joints[5:]):
            if visibility == 2:
                px, py = points[index]
                error = dist((x, y), (px * width, py * height))
                percent = 100 * error / scale
                by_joint[name].append((error, percent))
                distances.append(error)
                relative.append(percent)
                frame_errors.append(percent)
        if frame_errors:
            worst.append((frame, mean(frame_errors)))
    worst.sort(key=lambda row: (row[1] is not None, -(row[1] or 0), row[0]))
    breakdown = {name: (len(values), mean(p for p, _ in values), mean(r for _, r in values))
                 for name, values in by_joint.items() if values}
    return ClipScore(len(labels), in_view, found, mean(distances) if distances else None,
                     mean(relative) if relative else None, worst[:3], breakdown)


def overlay(path, raw, predictions, labels, target):
    from PIL import Image, ImageDraw

    width, height = labels["width"], labels["height"]
    first = next(r["start_frame"] for r in labels["ranges"]
                 if r["start_frame"] <= target <= r["end_frame"])
    last = next(r["end_frame"] for r in labels["ranges"]
                if r["start_frame"] <= target <= r["end_frame"])
    candidates = [i for i in range(first, last + 1) if predictions[i] is not None]
    frame = min(candidates, key=lambda i: abs(i - target)) if candidates else target
    with raw.open("rb") as handle:
        handle.seek(frame * width * height * 3)
        image = Image.frombytes("RGB", (width, height), handle.read(width * height * 3))
    image = image.resize((480, 360), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(image)
    points = predictions[frame]
    if points:
        xy = [(x * image.width, y * image.height) for x, y in points]
        for a, b in BODY_EDGES:
            draw.line([xy[a], xy[b]], fill="#00ffd5", width=2)
        for x, y in xy:
            draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill="#00ffd5")
    for x, y, visibility in labels["joints_2d"][frame][5:]:
        if visibility == 2:
            x, y = x * image.width / width, y * image.height / height
            draw.ellipse((x - 3, y - 3, x + 3, y + 3), outline="#ffbf49")
    draw.rectangle((0, 0, 479, 19), fill="#111111")
    caption = "33 points" if points else "no pose"
    draw.text((6, 4), f"{labels['clip']} / frame {frame} / {caption}", fill="white")
    image.save(path, optimize=True)
    print(f"IMAGE {path.name}: frame {frame}, {caption}", file=sys.stderr)


def fmt(value):
    return "n/a" if value is None else f"{value:.2f}"


def main(clips, scratch, evidence):
    index = json.loads((clips / "index.json").read_text())
    if tuple(index["joints"]) != JOINTS:
        raise ValueError("Clip index has a different joint order")
    scores = {}
    for clip in index["clips"]:
        name = clip["name"]
        labels = json.loads((clips / clip["labels"]).read_text())
        predictions = json.loads((scratch / f"{name}.json").read_text())
        scores[name] = score_clip(labels["joints_2d"], predictions,
                                  labels["width"], labels["height"])
        if name in EXAMPLES:
            overlay(evidence / f"{EXAMPLES[name]}.png", scratch / f"{name}.rgb",
                    predictions, labels, clip["contact_frame"])

    print("| Clip | Frames | Found / in view | Found % | Error px | Error % | Worst 3 frames | Gate |")
    print("| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |")
    for name, score in scores.items():
        worst = ", ".join(f"{frame} ({fmt(error)}%)" if error is not None
                          else f"{frame} (miss)" for frame, error in score.worst) or "n/a"
        gate = "PASS" if score.passed else "FAIL"
        print(f"| `{name}` | {score.total} | {score.found}/{score.in_view} | "
              f"{fmt(score.detection_pct)} | {fmt(score.mean_px)} | {fmt(score.mean_pct)} | {worst} | {gate} |")
    print("\n| Clip below gate | Joints at 10% or more (mean %; samples) |")
    print("| --- | --- |")
    for name, score in scores.items():
        if not score.passed:
            joints = ", ".join(f"{joint.replace('_', ' ')} {pct:.2f}% ({count})"
                               for joint, (count, _, pct) in score.joints.items() if pct >= 10)
            details = joints or ("None at 10% or more" if score.found else "No pose to score")
            print(f"| `{name}` | {details} |")
    print(f"\nSCORED clips={len(scores)} frames={sum(s.total for s in scores.values())} "
          f"in_view={sum(s.in_view for s in scores.values())} "
          f"found={sum(s.found for s in scores.values())} "
          f"passed={sum(s.passed for s in scores.values())}")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
