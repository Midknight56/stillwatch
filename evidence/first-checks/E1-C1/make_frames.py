import math
import sys
from pathlib import Path

from PIL import Image, ImageOps


def main(photo, output):
    output = Path(output)
    with Image.open(photo) as source:
        photo = ImageOps.exif_transpose(source).convert("RGB")
    photo.thumbnail((600, 444), Image.Resampling.LANCZOS)

    with (output / "frames-640x480.rgb").open("wb") as full, (
        output / "frames-320x240.rgb"
    ).open("wb") as half:
        for index in range(100):
            angle = math.tau * index / 100
            scale = 1 + 0.03 * math.sin(2 * angle)
            width = round(photo.width * scale)
            height = round(photo.height * scale)
            x = (640 - width) // 2 + round(8 * math.sin(angle))
            y = (480 - height) // 2 + round(6 * math.cos(angle))
            frame = Image.new("RGB", (640, 480), (96, 96, 96))
            frame.paste(photo.resize((width, height), Image.Resampling.LANCZOS), (x, y))
            full.write(frame.tobytes())
            half.write(frame.resize((320, 240), Image.Resampling.LANCZOS).tobytes())


if __name__ == "__main__":
    main(*sys.argv[1:])
