# SPDX-License-Identifier: Apache-2.0

import json
from math import degrees, dist
import unittest

from test_labels import CLIPS, JOINTS, read_avi


LIGHTS = {"day", "evening"}
EXTRAS = {"sofa_still", "sip_seated", "sip_standing", "sit_table"}
TUNE = CLIPS / "tune"


class TuneTest(unittest.TestCase):
    def test_motion_varies_from_source(self):
        from motion import catalogue, sample
        from tune_motion import takes

        originals = {clip.name: clip for clip in catalogue()}
        variants = list(takes())
        self.assertEqual(len({take.seed for take in variants}), len(variants))
        self.assertEqual(variants, list(takes()))
        for take in variants:
            clip, source = take.clip, originals[take.source]
            with self.subTest(clip=clip.name, source=source.name):
                original = sample(source, 0)
                tuned = sample(clip, 0)
                self.assertGreaterEqual(dist(original.origin[:2], tuned.origin[:2]), 0.3)
                self.assertGreaterEqual(abs(degrees(tuned.yaw - original.yaw)), 20)
                self.assertTrue(1.10 <= take.speed <= 1.25)
                if clip.action == source.action:
                    first, last = source.keys[1][0], source.keys[-1][0]
                    new_first, new_last = clip.keys[2][0], clip.keys[-1][0]
                    self.assertEqual(clip.keys[1], (take.delay, tuned))
                    self.assertNotEqual(first, new_first)
                    self.assertLessEqual(abs(last / take.speed - (new_last - take.delay)), 0.5)

    def test_rendered_corpus(self):
        path = TUNE / "index.json"
        self.assertTrue(path.is_file(), "Missing clips/tune/index.json")
        t3 = json.loads((CLIPS / "index.json").read_text(encoding="utf-8"))
        index = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(index.keys(), t3.keys())
        self.assertEqual(index["joints"], list(JOINTS))
        self.assertTrue(index["version"].startswith("0."))
        clips = index["clips"]
        names = {c["name"] for c in clips}
        self.assertGreaterEqual(len(clips), 40)
        self.assertEqual(len(names), len(clips))
        self.assertFalse(names & {c["name"] for c in t3["clips"]})
        actions = {c["action"] for c in t3["clips"]} | EXTRAS
        self.assertEqual({(c["action"], c["lighting"]) for c in clips},
                         {(action, light) for action in actions for light in LIGHTS})
        self.assertEqual({p.name for p in TUNE.glob("*.labels.json")},
                         {f"{name}.labels.json" for name in names})
        self.assertEqual({p.stem for p in (CLIPS / "out" / "tune").glob("*.avi")}, names)
        with (TUNE / "contact-sheet.png").open("rb") as source:
            self.assertEqual(source.read(8), b"\x89PNG\r\n\x1a\n")

        for clip in clips:
            name, action = clip["name"], clip["action"]
            with self.subTest(clip=name):
                self.assertEqual(clip.keys(), t3["clips"][0].keys())
                self.assertEqual(clip["labels"], f"{name}.labels.json")
                self.assertEqual(clip["video"], f"../out/tune/{name}.avi")
                label = json.loads((TUNE / clip["labels"]).read_text(encoding="utf-8"))
                count = label["frame_count"]
                self.assertTrue(120 <= count <= 300)
                self.assertEqual(label["clip"], name)
                self.assertEqual((label["width"], label["height"], label["fps"]), (640, 480, 15))
                self.assertEqual(read_avi(TUNE / clip["video"]), (640, 480, 66667, count, count))
                self.assertTrue(0 <= clip["contact_frame"] < count)
                end = -1
                for span in label["ranges"]:
                    self.assertEqual(span["start_frame"], end + 1)
                    end = span["end_frame"]
                    self.assertGreaterEqual(end, span["start_frame"])
                    self.assertIn(span["posture"], {"STANDING", "SITTING", "LYING"})
                    self.assertIn(span["zone"], {"FLOOR", "SOFA", "CHAIR", "BED"})
                    self.assertIn(span["object_use"], {None, "CUP"})
                self.assertEqual(end, count - 1)
                joints = label["joints_2d"]
                self.assertEqual(len(joints), count)
                for frame in joints:
                    self.assertEqual(len(frame), len(JOINTS))
                    for x, y, visibility in frame:
                        self.assertIn(visibility, {1, 2})
                        self.assertTrue(0 <= x < 640 and 0 <= y < 480)
                events = label["fall_events"]
                self.assertEqual(len(events), int(clip["category"] == "fall"))
                for event in events:
                    start, end, still = (event[key] for key in
                                         ("start_frame", "end_frame", "lying_still_from_frame"))
                    self.assertTrue(0 < start < end <= still <= count - 8)
                    self.assertNotEqual(joints[start - 1], joints[start])
                    self.assertNotEqual(joints[still - 1], joints[still])
                    self.assertEqual(joints[still:still + 8], [joints[still]] * 8)
                    self.assertTrue(any(span["start_frame"] <= still <= span["end_frame"]
                                        and (span["posture"], span["zone"]) == ("LYING", "FLOOR")
                                        for span in label["ranges"]))
                if action == "sofa_still":
                    settled = label["ranges"][-1]
                    self.assertEqual((settled["posture"], settled["zone"]), ("LYING", "SOFA"))
                    self.assertGreaterEqual(count - settled["start_frame"], 120)
                    self.assertEqual(joints[-120:], [joints[-1]] * 120)
                if action.startswith("sip"):
                    cups = [span for span in label["ranges"] if span["object_use"] == "CUP"]
                    self.assertTrue(cups)
                    self.assertEqual({span["posture"] for span in cups},
                                     {"STANDING" if action == "sip_standing" else "SITTING"})
                if action == "fall_get_up":
                    self.assertEqual(label["ranges"][-1]["posture"], "STANDING")
                if action in {"fall_forward", "fall_still"}:
                    self.assertEqual(label["ranges"][-1]["posture"], "LYING")
                if action == "sofa_occlusion":
                    self.assertTrue(any(sum(p[2] == 1 for p in frame) >= 6 for frame in joints))


if __name__ == "__main__":
    unittest.main()
