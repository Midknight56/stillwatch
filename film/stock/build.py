# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Build the film's pose reports and camera frames from real vision results on stock clips.

Inputs: the clip folders (one per clip id, each with clip.mp4) and the per frame report files
that src/vision/tests/t3_stock.py (or film/stock/film_clip.py, for the film clip) wrote for them. Nothing here changes a result: every posture,
fall flag, confidence and body point is copied from those files.

  python3 film/stock/build.py reports CLIPS REPORTS     writes film/film-reports.csv, film/film-filler.csv
                                                        and film/pictures/ (the family page camera pictures)
  python3 film/stock/build.py camera CLIPS REPORTS OUT  writes OUT/0000.png ... for the opening scene
"""

import csv
import subprocess
import sys
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FILM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FILM))
from render import THEME  # noqa: E402  one place for the film colours
sys.path.insert(0, str(FILM.parent / "src/vision"))
from camera_picture import picture  # noqa: E402  the same picture vision makes
# One real fall clip from the GMDCSA24 dataset (MIT licence): the same person walks, then falls.
STANDING_CLIP = "gmdcsa24-s2-fall17"
FALL_CLIP = "gmdcsa24-s2-fall17"
STANDING_FROM_MS = 800
STANDING_AT = 2.0
FALL_AT = 5.0
SWITCH_AT = 3.5
OPENING_END = 10.0
FPS = 20
SIDE = 300
BONES = ((11, 12), (11, 13), (13, 15), (12, 14), (14, 16), (11, 23), (12, 24), (23, 24),
         (23, 25), (25, 27), (24, 26), (26, 28), (27, 31), (28, 32), (0, 11), (0, 12))
NAMES = {"standing": "STANDING", "lying": "LYING"}


def rows(reports, clip):
    with (reports / f"{clip}.csv").open(newline="", encoding="utf-8") as source:
        return [dict(row, ms=int(row["ms"])) for row in csv.DictReader(source)]


def points(row):
    return [(float(row[f"p{i}x"]), float(row[f"p{i}y"])) if row[f"p{i}x"] else None for i in range(33)]


def report_row(row, clip, fall=None):
    flag = row["fall"] if fall is None else str(fall)
    out = {"posture": NAMES[row["posture"]], "fall": flag, "object": "NO_OBJECT",
           "confidence": row["confidence"], "clip": clip, "ms": row["ms"]}
    for index, point in enumerate(points(row)):
        out[f"p{index}x"], out[f"p{index}y"] = ((round(point[0] * 1000), round(point[1] * 1000))
                                                if point else ("", ""))
    return out


def pick(reports):
    standing = rows(reports, STANDING_CLIP)
    calm = [row for row in standing if row["posture"] == "standing" and row["ms"] >= STANDING_FROM_MS
            and int(row["confidence"]) >= 90 and sum(p is not None for p in points(row)) >= 20]
    if not calm:
        raise ValueError("No clear standing report in the standing clip")
    fall_rows = rows(reports, FALL_CLIP)
    falls = [row for row in fall_rows if row["fall"] == "1"]
    if len(falls) != 1 or falls[0]["posture"] != "lying":
        raise ValueError("The fall clip needs exactly one lying fall report")
    lying = [row for row in fall_rows if row["ms"] > falls[0]["ms"] and row["posture"] == "lying"
             and row["fall"] == "0" and row["ms"] <= falls[0]["ms"] + 6000]
    return calm[0], falls[0], lying


def still(video, ms):
    data = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{ms / 1000:.3f}", "-i", str(video),
         "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"],
        check=True, capture_output=True).stdout
    return Image.open(BytesIO(data))


def with_picture(clips, out, row, clip):
    """Add the family page picture: the clip frame at the report time with the same points."""
    name = f"picture-{clip}-{row['ms']}.jpg"
    path = FILM / "pictures" / name
    if not path.exists():
        frame = still(clips / clip / "clip.mp4", int(row["ms"]))
        path.write_bytes(picture(frame, points(row)))
    return dict(out, picture=name)


def write_reports(clips, reports):
    standing, fall, lying = pick(reports)
    (FILM / "pictures").mkdir(exist_ok=True)
    fields = list(report_row(standing, STANDING_CLIP)) + ["picture"]
    main = [with_picture(clips, report_row(standing, STANDING_CLIP), standing, STANDING_CLIP),
            with_picture(clips, report_row(fall, FALL_CLIP), fall, FALL_CLIP)] * 2
    step = max(1, len(lying) // 30)
    filler = [with_picture(clips, report_row(row, FALL_CLIP), row, FALL_CLIP)
              for row in lying[::step][:30]]
    if len(filler) < 30:
        raise ValueError("Not enough lying reports after the fall")
    for name, table in (("film-reports.csv", main), ("film-filler.csv", filler)):
        with (FILM / name).open("w", newline="", encoding="utf-8") as sink:
            writer = csv.DictWriter(sink, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(table)
    print(f"Standing report: {STANDING_CLIP} at {standing['ms']} ms. "
          f"Fall report: {FALL_CLIP} at {fall['ms']} ms. Filler: {len(filler)} lying reports.")


def size(video):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height", "-of", "csv=p=0", str(video)],
                         check=True, capture_output=True, text=True).stdout
    return tuple(map(int, out.split(",")))


def crop_box(video, table, start, end):
    width, height = size(video)
    side = min(width, height)
    shown = [p for row in table if start * 1000 <= row["ms"] <= end * 1000 for p in points(row) if p]
    xs = sorted(p[0] * width for p in shown)
    ys = sorted(p[1] * height for p in shown)
    cx = xs[len(xs) // 2] if xs else width / 2
    cy = ys[len(ys) // 2] if ys else height / 2
    x0 = int(min(max(0, cx - side / 2), width - side))
    y0 = int(min(max(0, cy - side / 2), height - side))
    return width, height, x0, y0, side


def frames(video, start, count, box):
    width, height, x0, y0, side = box
    data = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{start:.3f}", "-i", str(video),
         "-vf", f"fps={FPS},crop={side}:{side}:{x0}:{y0},scale={SIDE}:{SIDE}:flags=area",
         "-frames:v", str(count), "-f", "image2pipe", "-c:v", "png", "-"],
        check=True, capture_output=True).stdout
    images, mark = [], 0
    while mark < len(data):
        image = Image.open(BytesIO(data[mark:]))
        image.load()
        images.append(image.convert("RGB"))
        mark = data.find(b"\x89PNG", mark + 8)
        if mark < 0:
            break
    return images


def draw_result(image, row, box):
    width, height, x0, y0, side = box
    draw = ImageDraw.Draw(image)
    scale = SIDE / side
    where = [None if p is None else ((p[0] * width - x0) * scale, (p[1] * height - y0) * scale)
             for p in points(row)]
    for a, b in BONES:
        if where[a] and where[b]:
            draw.line((*where[a], *where[b]), fill=THEME["panel"], width=5)
            draw.line((*where[a], *where[b]), fill=THEME["sage"], width=3)
    for point in where:
        if point:
            draw.ellipse((point[0] - 3, point[1] - 3, point[0] + 3, point[1] + 3), fill=THEME["warm"])
    word = {"standing": "Standing", "sitting": "Sitting", "lying": "Lying"}.get(row["posture"], "No pose")
    text = f"Vision: {word}" + ("  Fall" if row["fall"] == "1" else "")
    face = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 15)
    length = draw.textlength(text, font=face)
    draw.rounded_rectangle((8, SIDE - 34, 24 + length, SIDE - 8), 8, fill=THEME["text"])
    draw.text((16, SIDE - 30), text, font=face, fill=THEME["panel"])


def write_camera(clips, reports, out):
    standing, fall, _ = pick(reports)
    out.mkdir(parents=True, exist_ok=False)
    if STANDING_CLIP == FALL_CLIP:
        print(f"Camera frames: {one_clip(clips, reports, out, fall)} in {out}")
        return
    plan = ((STANDING_CLIP, standing["ms"] / 1000 - STANDING_AT, 0, SWITCH_AT, standing["ms"]),
            (FALL_CLIP, fall["ms"] / 1000 - FALL_AT, SWITCH_AT, OPENING_END, fall["ms"]))
    index = 0
    for clip, offset, begin, end, report in plan:
        video = clips / clip / "clip.mp4"
        table = rows(reports, clip)
        # Frame the body as it is when its report goes to the guest.
        box = crop_box(video, table, report / 1000 - 1.0, report / 1000 + 1.5)
        count = round((end - begin) * FPS)
        images = frames(video, begin + offset, count, box)
        if len(images) != count:
            raise ValueError(f"{clip} gave {len(images)} of {count} frames")
        for frame, image in enumerate(images):
            ms = (begin + offset + frame / FPS) * 1000
            row = max((r for r in table if r["ms"] <= ms), key=lambda r: r["ms"])
            draw_result(image, row, box)
            image.save(out / f"{index:04d}.png")
            index += 1
    print(f"Camera frames: {index} in {out}")


def one_clip(clips, reports, out, fall):
    """One clip for the whole opening, played straight through on the film clock.

    The fall report lands at FALL_AT as before. Before the clip starts the first frame holds,
    and after it ends the last frame holds (the person lies still on the floor).
    """
    video = clips / FALL_CLIP / "clip.mp4"
    table = rows(reports, FALL_CLIP)
    box = crop_box(video, table, 0, table[-1]["ms"] / 1000)
    images = frames(video, 0, 10_000, box)
    offset = fall["ms"] / 1000 - FALL_AT
    count = round(OPENING_END * FPS)
    for index in range(count):
        at = min(max(0, round((index / FPS + offset) * FPS)), len(images) - 1)
        ms = at / FPS * 1000
        row = max((r for r in table if r["ms"] <= ms), key=lambda r: r["ms"])
        image = images[at].copy()
        draw_result(image, row, box)
        image.save(out / f"{index:04d}.png")
    return count


if __name__ == "__main__":
    mode, clips, reports, *rest = sys.argv[1:]
    if mode == "reports" and not rest:
        write_reports(Path(clips), Path(reports))
    elif mode == "camera" and len(rest) == 1:
        write_camera(Path(clips), Path(reports), Path(rest[0]))
    else:
        sys.exit(__doc__)
