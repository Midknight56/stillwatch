import argparse
import json
import math
from pathlib import Path
import struct
import sys
import tempfile
from time import perf_counter
import zlib

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
import numpy as np


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from motion import FPS, HEIGHT, WIDTH, catalogue, sample, smooth
from person import Person
from room import Room
from video import Video


JOINTS = (
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_hip", "right_hip", "left_knee",
    "right_knee", "left_ankle", "right_ankle",
)


def configure():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 8
    scene.eevee.shadow_ray_count = 4
    scene.render.resolution_x = WIDTH
    scene.render.resolution_y = HEIGHT
    scene.render.resolution_percentage = 100
    scene.render.fps = FPS
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 86
    scene.render.use_overwrite = True
    scene.view_settings.view_transform = "AgX"


def place_objects(room, person, clip, frame):
    wrist = person.world @ person.head("wrist.R")
    if clip.cup and clip.cup[0] <= frame <= clip.cup[1]:
        start, end = clip.cup
        carry = smooth(min(1, (frame - start) / 5, (end - frame) / 5))
        forward = person.world.to_quaternion() @ Vector((0, -1, 0))
        target = wrist + forward * 0.048 + Vector((0, 0.047, -0.019))
        room.cup.location = room.cup_rest.lerp(target, carry)
        room.cup.rotation_euler.y = -0.40 * max(0, min(1, (frame - 65) / 10, (94 - frame) / 10))
    else:
        room.cup.location = room.cup_rest
        room.cup.rotation_euler.y = 0

    if clip.book and clip.book[0] <= frame <= clip.book[1]:
        carry = smooth(min(1, (frame - clip.book[0]) / 7))
        room.book.location = room.book_rest.lerp(wrist + Vector((0, -0.04, -0.018)), carry)
        room.book.rotation_euler.x = carry * 0.24
    else:
        room.book.location = room.book_rest
        room.book.rotation_euler.x = 0


def project(room, person):
    joints = []
    for junction in person.joint_positions():
        ndc = world_to_camera_view(room.scene, room.camera, junction)
        x = round(ndc.x * WIDTH, 2)
        y = round((1 - ndc.y) * HEIGHT, 2)
        if ndc.z <= 0 or not (0 <= x < WIDTH and 0 <= y < HEIGHT):
            visibility = 0
        else:
            visibility = 1 if room.blocked(junction) else 2
        joints.append([x, y, visibility])
    return joints


def labels(clip, joints):
    ranges = []
    for i, (start, posture, zone, use) in enumerate(clip.ranges):
        end = clip.ranges[i + 1][0] if i + 1 < len(clip.ranges) else clip.count
        ranges.append(dict(start_frame=start, end_frame=end - 1, posture=posture, zone=zone, object_use=use))
    return dict(clip=clip.name, width=WIDTH, height=HEIGHT, fps=FPS, frame_count=clip.count,
                ranges=ranges, fall_events=[dict(zip(("start_frame", "end_frame", "lying_still_from_frame"), clip.fall))]
                if clip.fall else [], joints_2d=joints)


def write_labels(path, record):
    frames = record.pop("joints_2d")
    metadata = json.dumps(record, indent=2)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(metadata[:-2] + ',\n  "joints_2d": [\n')
        handle.write(",\n".join("    " + json.dumps(frame, separators=(",", ":")) for frame in frames))
        handle.write("\n  ]\n}\n")


def contact_sheet(covers, destination):
    width, height, columns, gap = 240, 180, 5, 5
    rows = math.ceil(len(covers) / columns)
    pixels = np.full((rows * (height + gap) + gap, columns * (width + gap) + gap, 3), 28, dtype=np.uint8)
    for i, path in enumerate(covers):
        image = bpy.data.images.load(str(path), check_existing=False)
        image.scale(width, height)
        rgba = np.empty(width * height * 4, dtype=np.float32)
        image.pixels.foreach_get(rgba)
        rgb = rgba.reshape(height, width, 4)[::-1, :, :3]
        y, x = (i // columns) * (height + gap) + gap, (i % columns) * (width + gap) + gap
        pixels[y:y + height, x:x + width] = (rgb * 255).round().clip(0, 255).astype(np.uint8)
        bpy.data.images.remove(image)

    def section(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    def scanlines():
        # PNG Sub filtering keeps full size photographs within the contact sheet budget.
        for row in pixels:
            delta = row.copy()
            delta[1:] -= row[:-1]
            yield b"\x01" + delta.tobytes()

    ihdr = struct.pack(">IIBBBBB", pixels.shape[1], pixels.shape[0], 8, 2, 0, 0, 0)
    destination.write_bytes(b"\x89PNG\r\n\x1a\n" + section(b"IHDR", ihdr)
                            + section(b"IDAT", zlib.compress(b"".join(scanlines()), 7)) + section(b"IEND", b""))


def draw(room, target):
    room.scene.render.filepath = str(target)
    bpy.ops.render.render(write_still=True)


def render_clip(clip, room, person, stage, preview, take=None):
    room.lighting(clip.lighting)
    cover = stage / f"{clip.name}.jpg"

    def pose_frame(pose, frame):
        person.pose(pose)
        place_objects(room, person, clip, frame)
        if take and clip.cup:
            start, end = (take.time(mark) for mark in (65, 94))
            ramp = 10 / take.speed
            room.cup.rotation_euler.y = -0.40 * max(0, min(1, (frame - start) / ramp, (end - frame) / ramp))

    if preview:
        pose_frame(sample(clip, clip.cover), clip.cover)
        draw(room, cover)
        visible = project(room, person)
        print(f"{clip.name}: {sum(joint[2] == 2 for joint in visible)} visible, "
              f"{sum(joint[2] == 1 for joint in visible)} behind furniture", flush=True)
        return cover

    frame_path = stage / "frame.jpg"
    coordinates = []
    previous = None
    with (stage / f"{clip.name}.avi").open("wb") as output:
        video = Video(output, WIDTH, HEIGHT, FPS)
        for frame in range(clip.count):
            pose = sample(clip, frame)
            changing_prop = bool(clip.cup and clip.cup[0] <= frame <= clip.cup[1]) or bool(
                clip.book and clip.book[0] <= frame <= clip.book[0] + 7)
            if previous != pose or changing_prop:
                pose_frame(pose, frame)
                draw(room, frame_path)
                jpeg = frame_path.read_bytes()
                joints = project(room, person)
            video.add(jpeg)
            coordinates.append(joints)
            if frame == clip.cover:
                cover.write_bytes(jpeg)
            previous = pose
        video.finish()
    write_labels(stage / f"{clip.name}.labels.json", labels(clip, coordinates))
    return cover


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true", help="Render one sample frame per clip.")
    parser.add_argument("--set", choices=("t3", "tune"), default="t3", help="Choose the clip set.")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    start = perf_counter()
    configure()
    room = Room()
    person = Person(HERE / "assets")
    root = HERE.parent / "clips"
    out = root / "out"
    if args.set == "tune":
        from tune_motion import takes
        from tune_room import TuneRoom

        variants = list(takes())
        clips = [take.clip for take in variants]
        layout = TuneRoom(room)
        root /= "tune"
        out /= "tune"
        video_directory = "../out/tune"
    else:
        clips = list(catalogue())
        variants = [None] * len(clips)
        video_directory = "out"
    out.mkdir(parents=True, exist_ok=True)
    if not args.preview:
        root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="render_", dir=out) as folder:
        stage = Path(folder)
        covers = []
        for i, (clip, take) in enumerate(zip(clips, variants), 1):
            if take:
                layout.set_take(take)
            covers.append(render_clip(clip, room, person, stage, args.preview, take))
            print(f"[{i}/{len(clips)}] {clip.name}", flush=True)
        sheet = stage / "contact-sheet.png"
        contact_sheet(covers, sheet)
        if args.preview:
            sheet.replace(out / "preview.png")
        else:
            for clip in clips:
                name = clip.name
                (stage / f"{name}.avi").replace(out / f"{name}.avi")
                (stage / f"{name}.labels.json").replace(root / f"{name}.labels.json")
            sheet.replace(root / "contact-sheet.png")
            index = {"version": "0.1", "joints": JOINTS, "clips": [
                dict(name=clip.name, category=clip.category, action=clip.action, lighting=clip.lighting,
                     video=f"{video_directory}/{clip.name}.avi", labels=f"{clip.name}.labels.json", contact_frame=clip.cover)
                for clip in clips
            ]}
            (stage / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8", newline="\n")
            (stage / "index.json").replace(root / "index.json")
    print(f"Rendered {len(covers)} clips in {perf_counter() - start:.1f} seconds" if not args.preview
          else f"Preview rendered in {perf_counter() - start:.1f} seconds", flush=True)


if __name__ == "__main__":
    main()
