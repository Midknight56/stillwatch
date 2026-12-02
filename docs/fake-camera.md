# Fake camera

Run these commands from the Stillwatch folder on the host. Use Python 3 with Pillow. Use FFmpeg for video files.

```sh
python3 scripts/fake-camera.py --synthetic
python3 scripts/fake-camera.py --frames /path/to/frames --fps 15 --once
python3 scripts/fake-camera.py --video /path/to/clip.mp4 --loop
```

Run one command at a time. Press Ctrl+C to stop the server.

Use names like `1.jpg`, `2.png`, and `10.jpeg` in a frame folder. The server reads them in number order at startup. It keeps their sizes and turns PNG images into JPEG images once.

Synthetic mode draws 450 numbered frames. The default size is 640 by 480 pixels. Set `--size WIDTHxHEIGHT` to change the size of synthetic or video frames.

The default rate is 15 frames per second. For a video, the server uses the clip rate if the FFmpeg companion program `ffprobe` can read it. Set `--fps` to choose a different rate.

Each viewer starts at frame zero. The server repeats the clip by default. Use `--once` to close the stream after the last frame.

## Connect Stillwatch

Use the stream URL as the input for the Stillwatch camera part. On the host, use `http://127.0.0.1:8081/stream.mjpg`. From the QNX guest, use `http://10.0.2.2:8081/stream.mjpg`.

The server listens on all host addresses by default. Use `--bind 127.0.0.1` for host tests only. Set `--port` to change the port. Use the same port in the stream URL.

Open `/health` on the same address to check that the server is listening. It returns `ok`.

For a real camera, use its MJPEG stream URL in place of the fake camera URL. MJPEG sends a series of JPEG images over HTTP. The camera must be reachable from the guest. Get the exact stream path from the camera settings or manual. The Stillwatch camera part that takes this URL is planned for work package 1-C2.
