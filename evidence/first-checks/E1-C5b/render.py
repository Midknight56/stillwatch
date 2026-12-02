"""Run the simulation renderer with a scratch output and custom dimensions."""

import argparse
from pathlib import Path
import shutil
import sys


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "sim"))
import render as simulation


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--size", default="640x480")
    parser.add_argument("--empty", action="store_true")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    simulation.WIDTH, simulation.HEIGHT = map(int, args.size.split("x"))
    simulation.configure()
    room = simulation.Room()
    if args.empty:
        for light in ("day", "evening"):
            room.lighting(light)
            simulation.draw(room, args.output / f"{light}.jpg")
        print(f"EMPTY references=2 size={args.size}", flush=True)
        return

    person = simulation.Person(args.assets)
    clips = list(simulation.catalogue())
    shutil.copyfile(ROOT / "clips" / "index.json", args.output / "index.json")
    for i, clip in enumerate(clips, 1):
        simulation.render_clip(clip, room, person, args.output, preview=False)
        print(f"RENDER {i}/{len(clips)} {clip.name} frames={clip.count} size={args.size}", flush=True)


if __name__ == "__main__":
    main()
