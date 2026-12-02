"""Decode the single JPEG stream written by sim/video.py."""

import io
import json
from pathlib import Path
import struct
import sys

from PIL import Image


def chunks(data):
    offset = 0
    while offset < len(data):
        tag, size = struct.unpack_from("<4sI", data, offset)
        start = offset + 8
        end = start + size
        if end > len(data):
            raise ValueError("Truncated AVI chunk")
        yield tag, data[start:end]
        offset = end + size % 2


def decode(video, size):
    (riff,) = chunks(video.read_bytes())
    if riff[0] != b"RIFF" or riff[1][:4] != b"AVI ":
        raise ValueError(f"Expected an AVI file: {video}")
    (stream,) = (payload[4:] for tag, payload in chunks(riff[1][4:])
                 if tag == b"LIST" and payload[:4] == b"movi")
    for tag, jpeg in chunks(stream):
        if tag != b"00dc":
            raise ValueError(f"Expected a JPEG frame: {video}")
        with Image.open(io.BytesIO(jpeg), formats=["JPEG"]) as image:
            if image.size != size:
                raise ValueError(f"Wrong frame size: {video}")
            yield image.convert("RGB")


def main(clips, videos, scratch):
    index = json.loads((clips / "index.json").read_text())
    for clip in index["clips"]:
        labels = json.loads((clips / clip["labels"]).read_text())
        name = clip["name"]
        size = labels["width"], labels["height"]
        output = scratch / f"{name}.rgb"
        with output.open("wb") as handle:
            count = 0
            for image in decode(videos / Path(clip["video"]).name, size):
                handle.write(image.tobytes())
                count += 1
        if count != labels["frame_count"] or count != len(labels["joints_2d"]):
            raise ValueError(f"{name}: {count} decoded frames do not match the labels")
        print(f"{name} {count} {size[0]}x{size[1]} {labels['fps']}", flush=True)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
