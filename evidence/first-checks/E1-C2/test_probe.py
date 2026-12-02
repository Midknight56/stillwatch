import io
import unittest

from camera_reader import FrameStats, read_frame

JPEG = b"\xff\xd8" + b"payload\r\n--frame\r\n" + b"\xff\xd9"


class ReaderTests(unittest.TestCase):
    def part(self, sequence=301, payload=JPEG):
        return io.BytesIO(
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n"
            + f"Content-Length: {len(JPEG)}\r\n".encode()
            + f"X-Sequence: {sequence}\r\n".encode()
            + b"X-Clip-Frame: 1\r\n\r\n"
            + payload + b"\r\n"
        )

    def test_reads_exact_payload_even_with_boundary_bytes(self):
        self.assertEqual(read_frame(self.part()), (301, 1, JPEG))

    def test_rejects_truncated_frame(self):
        with self.assertRaises(ValueError):
            read_frame(self.part(payload=JPEG[:4]))

    def test_accepts_clean_pacing_and_clip_wrap(self):
        stats = FrameStats(rate=10, count=305)
        for sequence in range(305):
            stats.record(sequence, sequence % 300, 100 + sequence / 10)
        self.assertEqual(stats.problems(), [])

    def test_rejects_sequence_gaps_and_wrong_clip_numbers(self):
        stats = FrameStats(rate=10, count=4)
        for sequence, clip, arrival in [(0, 0, 0), (2, 2, 0.1),
                                         (1, 1, 0.2), (3, 4, 0.3)]:
            stats.record(sequence, clip, arrival)
        self.assertIn("sequence gap", stats.problems())
        self.assertIn("out of order", stats.problems())
        self.assertIn("clip number mismatch", stats.problems())

    def test_rejects_incomplete_stream(self):
        stats = FrameStats(rate=10, count=11)
        for sequence in range(10):
            stats.record(sequence, sequence, sequence / 10)
        self.assertIn("wrong frame count", stats.problems())

    def test_rejects_latency_growth_even_if_average_rate_recovers(self):
        stats = FrameStats(rate=10, count=31)
        for sequence in range(31):
            delay = 0.6 if 10 <= sequence < 20 else 0
            stats.record(sequence, sequence, sequence / 10 + delay)
        self.assertIn("arrival drift exceeds 0.5 s", stats.problems())


if __name__ == "__main__":
    unittest.main()
