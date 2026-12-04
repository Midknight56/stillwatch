# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from camera_picture import BONES, SIDE, body_square, picture, store


class CameraPictureTest(unittest.TestCase):
    def test_crops_a_square_around_the_body_and_draws_the_points(self):
        points = [None] * 33
        points[11], points[12] = (0.70, 0.40), (0.80, 0.40)
        points[27] = (0.75, 0.80)
        left, top, side = body_square(points, 1920, 1080)
        self.assertTrue(left <= 0.70 * 1920 and 0.80 * 1920 <= left + side)
        self.assertTrue(top <= 0.40 * 1080 and 0.80 * 1080 <= top + side)
        self.assertLess(side, 1080)
        data = picture(Image.new("RGB", (1920, 1080), "black"), points)
        image = Image.open(BytesIO(data))
        self.assertEqual((image.format, image.size), ("JPEG", (SIDE, SIDE)))
        self.assertIn((11, 12), BONES)
        shoulder = ((0.75 * 1920 - left) * SIDE / side, (0.40 * 1080 - top) * SIDE / side)
        self.assertGreater(image.getpixel(tuple(map(round, shoulder)))[1], 60)
        self.assertLess(max(image.getpixel((3, SIDE - 3))), 30)

    def test_no_points_gives_the_middle_of_the_frame(self):
        self.assertEqual(body_square([None] * 33, 1920, 1080), (420, 0, 1080))

    def test_store_replaces_the_whole_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "camera.jpg"
            store(b"first", str(path))
            store(b"second", str(path))
            self.assertEqual(path.read_bytes(), b"second")
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), ["camera.jpg"])
            # Only the owner (the web user on the device) may read the picture.
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
