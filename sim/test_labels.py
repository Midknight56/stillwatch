import json
import pathlib
import struct
import unittest


CLIPS = pathlib.Path(__file__).resolve().parents[1] / "clips"
JOINTS = (
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_hip", "right_hip", "left_knee",
    "right_knee", "left_ankle", "right_ankle",
)
NORMAL = {
    "stand", "walk", "sit_sofa", "stand_up", "sip", "lie_bed", "lie_sofa", "pick_up",
}
FALLS = {
    "fall_forward", "fall_backward", "fall_side", "chair_slide", "fall_still", "fall_get_up",
}
HARD = {"sofa_occlusion", "far_side"}


def read_avi(path):
    with path.open("rb") as video:
        header = video.read(256)
        assert header[:4] == b"RIFF"
        assert header[8:12] == b"AVI "
        offset = header.index(b"avih") + 8
        values = struct.unpack_from("<10I", header, offset)
        movi = header.index(b"movi") + 4
        end = movi - 4 + struct.unpack_from("<I", header, movi - 8)[0]
        video.seek(movi)
        images = 0
        while video.tell() < end:
            tag, size = struct.unpack("<4sI", video.read(8))
            assert tag == b"00dc" and video.read(2) == b"\xff\xd8"
            video.seek(size - 4, 1)
            assert video.read(2) == b"\xff\xd9"
            video.seek(size % 2, 1)
            images += 1
        assert video.tell() == end and video.read(4) == b"idx1"
    return values[8], values[9], values[0], values[4], images


class LabelTest(unittest.TestCase):
    def test_clip_corpus(self):
        index_path = CLIPS / "index.json"
        self.assertTrue(index_path.is_file(), "Missing clips/index.json. Run sim/render_all.sh.")
        index = json.loads(index_path.read_text(encoding="utf-8"))
        self.assertEqual(index["joints"], list(JOINTS))
        clips = index["clips"]
        self.assertGreaterEqual(len(clips), 20)
        self.assertEqual(len({clip["name"] for clip in clips}), len(clips))
        for category, minimum, actions in [("normal", 10, NORMAL), ("fall", 6, FALLS), ("hard", 2, HARD)]:
            group = [clip for clip in clips if clip["category"] == category]
            self.assertGreaterEqual(len(group), minimum)
            self.assertTrue(actions <= {clip["action"] for clip in group})
            if category == "normal":
                self.assertEqual({clip["lighting"] for clip in group}, {"day", "evening"})
        self.assertEqual({p.stem for p in (CLIPS / "out").glob("*.avi")}, {c["name"] for c in clips})
        self.assertEqual({p.name for p in CLIPS.glob("*.labels.json")}, {f"{c['name']}.labels.json" for c in clips})
        for clip in clips:
            with self.subTest(clip=clip["name"]):
                name = clip["name"]
                self.assertIn(clip["category"], {"normal", "fall", "hard"})
                self.assertIn(clip["lighting"], {"day", "evening"})
                labels = json.loads((CLIPS / f"{name}.labels.json").read_text(encoding="utf-8"))
                count = labels["frame_count"]
                self.assertEqual(labels["clip"], name)
                self.assertEqual((labels["width"], labels["height"], labels["fps"]), (640, 480, 15))
                self.assertTrue(120 <= count <= 300)
                self.assertEqual(read_avi(CLIPS / "out" / f"{name}.avi"), (640, 480, 66667, count, count))
                next_start = 0
                for span in labels["ranges"]:
                    self.assertEqual(span["start_frame"], next_start)
                    self.assertGreaterEqual(span["end_frame"], next_start)
                    self.assertIn(span["posture"], {"STANDING", "SITTING", "LYING"})
                    self.assertIn(span["zone"], {"FLOOR", "BED", "SOFA", "CHAIR"})
                    self.assertIn(span["object_use"], {None, "CUP"})
                    next_start = span["end_frame"] + 1
                self.assertEqual(next_start, count)
                events = labels["fall_events"]
                self.assertEqual(bool(events), clip["category"] == "fall")
                for event in events:
                    start, end, still = (event[key] for key in ("start_frame", "end_frame", "lying_still_from_frame"))
                    self.assertTrue(0 <= start < end <= still < count)
                    self.assertTrue(any(
                        span["start_frame"] <= still <= span["end_frame"]
                        and span["posture"] == "LYING" and span["zone"] == "FLOOR"
                        for span in labels["ranges"]
                    ))
                frames = labels["joints_2d"]
                self.assertEqual(len(frames), count)
                for event in events:
                    start = event["start_frame"]
                    still = event["lying_still_from_frame"]
                    self.assertNotEqual(frames[start - 1], frames[start])
                    self.assertNotEqual(frames[still - 1], frames[still])
                    self.assertTrue(all(joints == frames[still] for joints in frames[still:still + 8]))
                for frame in frames:
                    self.assertEqual(len(frame), len(JOINTS))
                    for x, y, visibility in frame:
                        self.assertTrue(abs(x) < 2000 and abs(y) < 2000)
                        self.assertIn(visibility, {0, 1, 2})
                        if visibility:
                            self.assertTrue(0 <= x < 640 and 0 <= y < 480)
                if clip["action"] == "sip":
                    self.assertTrue(any(span["object_use"] == "CUP" for span in labels["ranges"]))
                if clip["action"] == "sofa_occlusion":
                    self.assertTrue(any(sum(joint[2] == 1 for joint in frame) >= 6 for frame in frames))

    def test_contact_sheet(self):
        sheet = CLIPS / "contact-sheet.png"
        self.assertTrue(sheet.is_file(), "Missing clips/contact-sheet.png.")
        self.assertLess(sheet.stat().st_size, 2_000_000)
        with sheet.open("rb") as source:
            self.assertEqual(source.read(8), b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main()
