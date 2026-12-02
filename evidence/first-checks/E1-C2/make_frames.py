import argparse
import random
from pathlib import Path

from PIL import Image, ImageDraw


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("width", type=int)
    parser.add_argument("height", type=int)
    args = parser.parse_args()
    width, height = args.width, args.height
    args.folder.mkdir(parents=True, exist_ok=True)
    background = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(background)
    colors = random.Random(12)
    for y in range(0, height, 12):
        for x in range(0, width, 12):
            value = colors.randrange(25, 180)
            draw.rectangle((x, y, x + 11, y + 11), fill=(value, value, value + 40))
    for frame in range(300):
        image = background.copy()
        draw = ImageDraw.Draw(image)
        x = (7 * frame) % (width - 90)
        y = (5 * frame) % (height - 90)
        draw.ellipse((x, y, x + 89, y + 89), fill="#f4b92c")
        draw.rectangle((6, 6, 82, 26), fill="black")
        draw.text((10, 10), f"Frame {frame:03d}", fill="white")
        image.save(args.folder / f"{frame:03d}.jpg", quality=85)
    print(f"generated=300 size={width}x{height}")


if __name__ == "__main__":
    main()
