# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from camera_picture import BONES, LONG_SIDE, picture, store


class CameraPictureTest(unittest.TestCase):
    def test_scales_the_frame_and_draws_the_points(self):
        points = [None] * 33
        points[11], points[12] = (0.25, 0.5), (0.75, 0.5)
        data = picture(Image.new("RGB", (1920, 1080), "black"), points)
        image = Image.open(BytesIO(data))
        self.assertEqual((image.format, max(image.size)), ("JPEG", LONG_SIDE))
        self.assertIn((11, 12), BONES)
        middle = image.getpixel((image.width // 2, image.height // 2))
        self.assertGreater(middle[1], 60)  # the shoulder line crosses the middle
        self.assertLess(max(image.getpixel((5, 5))), 30)  # the rest of the frame is untouched

    def test_store_replaces_the_whole_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "camera.jpg"
            store(b"first", str(path))
            store(b"second", str(path))
            self.assertEqual(path.read_bytes(), b"second")
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), ["camera.jpg"])


if __name__ == "__main__":
    unittest.main()
