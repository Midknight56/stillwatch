import argparse
import time
from http.client import parse_headers
from urllib.request import ProxyHandler, build_opener


def read_frame(stream):
    boundary = stream.readline(64)
    if boundary == b"--frame--\r\n":
        return None
    if boundary != b"--frame\r\n":
        raise ValueError("missing frame boundary")
    headers = parse_headers(stream)
    size = int(headers["Content-Length"])
    if headers["Content-Type"] != "image/jpeg" or not 4 <= size <= 8_000_000:
        raise ValueError("invalid frame headers")
    payload = stream.read(size)
    if (len(payload) != size or not payload.startswith(b"\xff\xd8")
            or not payload.endswith(b"\xff\xd9") or stream.read(2) != b"\r\n"):
        raise ValueError("invalid or truncated JPEG frame")
    return int(headers["X-Sequence"]), int(headers["X-Clip-Frame"]), payload


class FrameStats:
    def __init__(self, rate, count):
        self.rate = rate
        self.count = count
        self.sequences = []
        self.clips = []
        self.first = self.last = None
        self.max_drift = 0.0
        self.max_gap = 0.0
        self.gaps = 0
        self.reordered = 0
        self.bad_clips = 0

    def record(self, sequence, clip, arrival):
        if self.first is None:
            self.first = arrival
        else:
            self.max_gap = max(self.max_gap, arrival - self.last)
        previous = self.sequences[-1] if self.sequences else -1
        self.gaps += max(0, sequence - previous - 1)
        self.reordered += sequence <= previous
        self.bad_clips += clip != sequence % 300
        self.sequences.append(sequence)
        self.clips.append(clip)
        self.last = arrival
        self.max_drift = max(self.max_drift, abs(self.drift))

    @property
    def drift(self):
        if not self.sequences:
            return 0.0
        return self.last - self.first - self.sequences[-1] / self.rate

    @property
    def fps(self):
        if len(self.sequences) < 2 or self.last <= self.first:
            return 0.0
        return (len(self.sequences) - 1) / (self.last - self.first)

    def problems(self):
        problems = []
        if len(self.sequences) != self.count:
            problems.append("wrong frame count")
        if self.gaps:
            problems.append("sequence gap")
        if self.reordered:
            problems.append("out of order")
        if self.bad_clips:
            problems.append("clip number mismatch")
        if abs(self.fps - self.rate) > self.rate * 0.02:
            problems.append("rate differs by more than 2 percent")
        if self.max_drift > 0.5:
            problems.append("arrival drift exceeds 0.5 s")
        return problems


def frame_ranges(values):
    if not values:
        return "(none)"
    ranges = []
    start = end = values[0]
    for value in values[1:]:
        if value != end + 1:
            ranges.append(str(start) if start == end else f"{start}..{end}")
            start = value
        end = value
    ranges.append(str(start) if start == end else f"{start}..{end}")
    return " ".join(ranges)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("rate", type=int, choices=(10, 15))
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    if args.seconds < 1:
        parser.error("seconds must be positive")
    stats = FrameStats(args.rate, args.rate * args.seconds)
    clock = time.monotonic
    stream_error = None
    try:
        opener = build_opener(ProxyHandler({}))
        with opener.open(args.url, timeout=5) as response:
            if (response.headers.get_content_type() != "multipart/x-mixed-replace"
                    or response.headers.get_param("boundary") != "frame"):
                raise ValueError("unexpected stream content type")
            while True:
                frame = read_frame(response)
                if frame is None:
                    break
                sequence, clip, _ = frame
                stats.record(sequence, clip, clock())
    except (OSError, TypeError, ValueError) as error:
        stream_error = str(error)
    print(f"frames={len(stats.sequences)}/{stats.count} fps={stats.fps:.3f} "
          f"sequence_gaps={stats.gaps} out_of_order={stats.reordered} "
          f"clip_mismatches={stats.bad_clips}")
    print(f"arrival_drift_final_s={stats.drift:+.4f} "
          f"arrival_drift_max_abs_s={stats.max_drift:.4f} "
          f"max_frame_gap_s={stats.max_gap:.4f}")
    print(f"sequence: {frame_ranges(stats.sequences)}")
    print(f"clip_frames: {frame_ranges(stats.clips)}")
    problems = stats.problems()
    if stream_error:
        problems.append(stream_error)
    print("probe=" + ("FAIL " + "; ".join(problems) if problems else "PASS"))
    return bool(problems)


if __name__ == "__main__":
    raise SystemExit(main())
