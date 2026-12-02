import unittest

from score import LANDMARKS, score_clip


class PoseScoreTest(unittest.TestCase):
    def test_visible_joint_distances_and_misses(self):
        # The labelled nose to ankle chain is 100 pixels tall.
        joints = [[0, 0, 2] for _ in range(17)]
        for start, y in ((5, 20), (7, 30), (9, 40), (11, 50), (13, 75), (15, 100)):
            joints[start] = [0, y, 2]
            joints[start + 1] = [0, y, 2]
        joints[9][2] = 1
        joints[10][2] = 0
        predicted = [[0, 0] for _ in range(33)]
        points = [0, 2, 5, 7, 8, *range(11, 17), *range(23, 29)]
        self.assertEqual(tuple(LANDMARKS), tuple(points))
        for index, (x, y, _) in zip(points, joints):
            predicted[index] = [(x + 3) / 100, (y + 4) / 200]
        predicted[15] = predicted[16] = [9, 9]
        hidden = [[x, y, 1] for x, y, _ in joints]
        scored = score_clip([joints, hidden, joints], [predicted, predicted, None], 100, 200)
        self.assertEqual((scored.total, scored.in_view, scored.found), (3, 2, 1))
        self.assertAlmostEqual(scored.mean_px, 5)
        self.assertAlmostEqual(scored.mean_pct, 5)
        self.assertEqual(scored.worst[0], (2, None))
        self.assertEqual(len(scored.joints), 10)
        self.assertFalse(scored.passed)

    def test_gate_at_exact_cutoffs(self):
        joints = [[0, 0, 2] for _ in range(17)]
        joints[15][1] = joints[16][1] = 100
        prediction = [[0.09, y / 200] for y in [0] * 27 + [100, 100] + [0] * 4]
        self.assertTrue(score_clip([joints] * 10, [prediction] * 9 + [None], 100, 200).passed)
        for point in prediction:
            point[0] = 0.10
        self.assertFalse(score_clip([joints], [prediction], 100, 200).passed)

    def test_frame_count_mismatch_is_an_error(self):
        with self.assertRaises(ValueError):
            score_clip([[[0, 0, 2]] * 17], [], 100, 200)


if __name__ == "__main__":
    unittest.main()
