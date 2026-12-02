import argparse
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("rate", type=int, choices=(10, 15))
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    if args.seconds < 1:
        parser.error("seconds must be positive")
    frames = [(args.folder / f"{number:03d}.jpg").read_bytes() for number in range(300)]

    class Camera(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/health":
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"camera ready\n")
                return
            if self.path != "/stream":
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            start = time.monotonic()
            try:
                for sequence in range(args.seconds * args.rate):
                    clip = sequence % len(frames)
                    frame = frames[clip]
                    delay = start + sequence / args.rate - time.monotonic()
                    if delay > 0:
                        time.sleep(delay)
                    header = (f"--frame\r\nContent-Type: image/jpeg\r\n"
                              f"Content-Length: {len(frame)}\r\nX-Sequence: {sequence}\r\n"
                              f"X-Clip-Frame: {clip}\r\n\r\n").encode("ascii")
                    self.wfile.write(header + frame + b"\r\n")
                self.wfile.write(b"--frame--\r\n")
            except (BrokenPipeError, ConnectionResetError):
                self.log_message("reader closed the stream")

    with HTTPServer(("127.0.0.1", args.port), Camera) as server:
        print(f"port={server.server_port} clip_frames={len(frames)} "
              f"mean_jpeg_bytes={sum(map(len, frames)) // len(frames)}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
