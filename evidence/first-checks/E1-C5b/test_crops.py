import unittest

import numpy as np

from crops import background_box, crop_frame, label_box, map_points


class CropTests(unittest.TestCase):
    def test_label_box_is_square_and_padded(self):
        joints = [[20, 30, 2], [50, 90, 2], [55, 75, 1], [900, 900, 0]]
        self.assertEqual(label_box(joints), (-8, 15, 90))
        self.assertIsNone(label_box([[900, 900, 0]]))

    def test_crop_keeps_its_origin_at_the_image_edge(self):
        frame = np.full((100, 200, 3), 255, dtype=np.uint8)
        box = (-20, 10, 100)
        cropped = crop_frame(frame, box)
        self.assertEqual(cropped.shape, (256, 256, 3))
        self.assertEqual(cropped[128, 0].tolist(), [0, 0, 0])
        self.assertEqual(cropped[128, 128].tolist(), [255, 255, 255])
        self.assertEqual(map_points([[0.5, 0.5]], box, 200, 100), [[0.15, 0.6]])
        self.assertIsNone(map_points(None, box, 200, 100))

    def test_background_box_works_for_a_still_person_and_ignores_speckles(self):
        room = np.full((128, 160, 3), 120, dtype=np.uint8)
        frame = room.copy()
        frame[32:96, 48:80] = 65
        frame[110, 140] = 255
        self.assertEqual(background_box(frame, room), (16, 16, 96))
        self.assertEqual(background_box(frame, room), (16, 16, 96))
        self.assertIsNone(background_box(room, room))

    def test_background_box_rejects_a_different_frame_size(self):
        with self.assertRaisesRegex(ValueError, "size"):
            background_box(np.zeros((32, 40, 3), dtype=np.uint8),
                           np.zeros((20, 40, 3), dtype=np.uint8))


if __name__ == "__main__":
    unittest.main()
