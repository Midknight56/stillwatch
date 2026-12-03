# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Check the scoring contract before running the external clips."""

import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from t3_real import FPS, clip_score, fall_spans, posture_at, posture_spans, read_clips, stamp_ms, summarize


class RealClipScoring(unittest.TestCase):
    def test_fall_labels_accept_source_variants(self):
        self.assertEqual(fall_spans(
            "Falling (BW)[2 to 4]; Fall (SW) [4 to 11]; Walking[0 to 1.8]"),
            ((2000, 4000), (4000, 11000)))
        self.assertEqual(fall_spans("Falling (BW[5.9 to 10]"), ((5900, 10000),))
        self.assertEqual(fall_spans("Falling (BW)[2.3 6]"), ((2300, 6000),))
        self.assertEqual(fall_spans("Falling (FW); Sitting[0 to 1.7]"), ())
        with self.assertRaises(ValueError):
            fall_spans("Falling (FW)[4 to 3]")

    def test_fall_window_is_inclusive_and_counts_once_per_clip(self):
        spans = ((1400, 2500), (5000, 6000))
        self.assertTrue(clip_score("Fall", spans, [1400, 3500, 7000]).hit)
        self.assertTrue(clip_score("Fall", spans, [3500]).hit)
        self.assertFalse(clip_score("Fall", spans, [1399, 3501, 7001]).hit)
        self.assertFalse(clip_score("Fall", spans, [1399]).false_alarm)
        self.assertFalse(clip_score("Fall", (), [5000]).hit)

    def test_daily_activity_counts_one_false_alarm_per_clip(self):
        self.assertTrue(clip_score("ADL", (), [0, 1000]).false_alarm)
        self.assertFalse(clip_score("ADL", (), []).false_alarm)

    def test_sample_stamps_follow_t3(self):
        self.assertEqual(FPS, 15)
        self.assertEqual([stamp_ms(i) for i in (0, 1, 2, 15)], [0, 66, 133, 1000])

    def test_posture_scores_only_clear_label_spans(self):
        spans = posture_spans("Sitting[0 to 0.6; 2 to 2.5]; Walking[0.5 to 1]; "
                              "Standing[0.8 to 1.3]; Sleeping[4 to 3]; Sleeping[3 to 4]")
        falls = ((2200, 2600),)
        self.assertEqual(posture_at(spans, falls, 200), "sitting")
        self.assertIsNone(posture_at(spans, falls, 550))
        self.assertEqual(posture_at(spans, falls, 900), "standing")
        self.assertIsNone(posture_at(spans, falls, 1500))
        self.assertIsNone(posture_at(spans, falls, 2250))
        self.assertEqual(posture_at(spans, falls, 3500), "lying")

    def test_inventory_counts_missing_labels_and_tags_metadata(self):
        with TemporaryDirectory() as root:
            subject = Path(root) / "Subject 4"
            subject.mkdir()
            for kind, time, description, classes in (
                    ("Fall", "Day (Lights Off)", "only waist to toe is visible after falling",
                     "Falling (FW); Sitting[0 to 1.7]"),
                    ("ADL", "Day (Lights On)", "Reading on the bed", "Sitting[0 to 8]")):
                (subject / kind).mkdir()
                (subject / kind / "01.mp4").touch()
                with (subject / f"{kind}.csv").open("w", newline="") as output:
                    writer = csv.writer(output)
                    writer.writerow(["File Name", "Time of Recording", "Description", " Classes"])
                    writer.writerow(["01.mp4", time, description, classes])
            daily, fall = read_clips(Path(root))
            self.assertFalse(daily.dim)
            self.assertTrue(fall.dim)
            self.assertTrue(fall.hidden)
            self.assertEqual(fall.spans, ())
            (subject / "ADL" / "02.mp4").touch()
            with self.assertRaisesRegex(ValueError, "inventory"):
                read_clips(Path(root))

    def test_summary_keeps_clip_and_frame_denominators(self):
        total = summarize([
            {"kind": "Fall", "hit": True, "false_alarm": False, "labelled": True,
             "unknown": 3, "frames": 30},
            {"kind": "Fall", "hit": False, "false_alarm": False, "labelled": False,
             "unknown": 5, "frames": 15},
            {"kind": "ADL", "hit": False, "false_alarm": True, "labelled": True,
             "unknown": 1, "frames": 12},
        ])
        self.assertEqual(total, (1, 2, 1, 1, 9, 57, 1))

    def test_one_clip_summary_uses_numbers(self):
        total = summarize([
            {"kind": "Fall", "hit": False, "false_alarm": False, "labelled": True,
             "unknown": 1, "frames": 4},
        ])
        self.assertEqual("/".join(map(str, total)), "0/1/0/0/1/4/0")


if __name__ == "__main__":
    unittest.main()
