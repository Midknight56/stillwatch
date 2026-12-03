# First check E1-C5b: Pose on a small person

Result: FAIL. No trial passed all 20 clips. The label crop with Heavy passed 15. The empty room crop with Full passed 12.

Date: 2026-12-02. Machine label: stillwatch-g4.

## What I ran

I ran these commands from the worktree in WSL Ubuntu 24.04. The guest had four virtual CPUs and 4 GB of memory. The test came first. It checks crop size, point mapping at an image edge, finding a still person, and rejecting a reference with the wrong size. [Before](E1-C5b/before.log), [after](E1-C5b/after.log).

```bash
e=evidence/first-checks/E1-C5b
scratch=/tmp/stillwatch-g4-c5b
base=/mnt/d/Projects/qnx-entries/stillwatch/clips/out
python3 -m venv --system-site-packages /tmp/stillwatch-g4-c5b-env
/tmp/stillwatch-g4-c5b-env/bin/python -m pip install numpy
PYTHONDONTWRITEBYTECODE=1 /tmp/stillwatch-g4-c5b-env/bin/python "$e/test_crops.py" -v > "$e/before.log" 2>&1
PYTHONDONTWRITEBYTECODE=1 /tmp/stillwatch-g4-c5b-env/bin/python "$e/test_crops.py" -v > "$e/after.log" 2>&1
bash "$e/guest_setup.sh" "$scratch"
bash "$e/render_all.sh" "$scratch/empty" --empty > "$scratch/empty.log" 2>&1
qvm put stillwatch-g4-1 "$e/test_crops.py" /tmp/e1-c5b
qvm ssh stillwatch-g4-1 python3 /tmp/e1-c5b/test_crops.py -v
```

All 20 clips start with visible joints. For the empty room, I used the same scene, camera, picture size, and furniture. I left out the person. I rendered one reference per light setup. The renderer runs with no window and writes to scratch.

```text
ModuleNotFoundError: No module named 'crops'
Ran 4 tests in 0.009s
OK
Ran 4 tests in 0.007s
OK
EMPTY references=2 size=640x480
```

For the label crop, I boxed all labelled joints within the frame, including joints behind furniture. For the room crop, I compared each pixel to the matching empty image. A difference of at least 30 in any color channel marked that pixel. A block of 8 by 8 pixels needed at least 12 marks. I boxed the group of touching blocks with the most marks. I gave the pose model no frame when no block qualified. Both crops use a square whose side is 1.5 times the longer box edge. I scaled the squares to 256 by 256 pixels, then mapped the returned points back to the original image. [Pose model input](https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/modules/pose_landmark/pose_landmark_by_roi_cpu.pbtxt).

The 2× test scales each original frame to 1280 by 960 pixels. I set the detector to run on every image and used the Full pose model. The larger render uses the same camera at 1280 by 720 pixels. This keeps the horizontal view and changes the vertical view. I made new joint labels at that size and ran the unchanged C5 probe. [Detector settings](https://chuoling.github.io/mediapipe/solutions/pose.html).

```bash
bash "$e/run_guest.sh" labels full "$base" clips "$scratch/labels-full"
PYTHONDONTWRITEBYTECODE=1 python3 "$e/report_scores.py" clips "$scratch/labels-full" | tee "$scratch/labels-full/scores.md"
bash "$e/run_guest.sh" background full "$base" clips "$scratch/background-full" "$scratch/empty"
PYTHONDONTWRITEBYTECODE=1 python3 "$e/report_scores.py" clips "$scratch/background-full" | tee "$scratch/background-full/scores.md"
bash "$e/run_guest.sh" upscaled full "$base" clips "$scratch/upscaled-full"
PYTHONDONTWRITEBYTECODE=1 python3 "$e/report_scores.py" clips "$scratch/upscaled-full" | tee "$scratch/upscaled-full/scores.md"
bash "$e/render_all.sh" "$scratch/big" --size 1280x720 > "$scratch/big-render.log" 2>&1
bash "$e/run_guest.sh" big full "$scratch/big" "$scratch/big" "$scratch/big-full"
PYTHONDONTWRITEBYTECODE=1 python3 "$e/report_scores.py" "$scratch/big" "$scratch/big-full" | tee "$scratch/big-full/scores.md"
```

The guest package `python3-mediapipe-cpu-0.10.26-r0` supplied the Full model and the detector. Its Python interface supports Heavy through `model_complexity=2`. I fetched the Heavy file from the same address used by that interface. I chose the Full route with the most clips passing for the Heavy test. [Model download code](https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/python/solutions/download_utils.py).

```bash
mp=/usr/lib/python3.14/site-packages/mediapipe/modules
qvm sudo stillwatch-g4-1 apk info -L python3-mediapipe-cpu | grep -E pose_landmark
qvm ssh stillwatch-g4-1 sha256sum "$mp/pose_landmark/pose_landmark_full.tflite" "$mp/pose_detection/pose_detection.tflite"
curl --fail --silent --show-error --location --retry 2 \
  --output "$scratch/pose_landmark_heavy.tflite" \
  https://storage.googleapis.com/mediapipe-assets/pose_landmark_heavy.tflite
stat -c %s "$scratch/pose_landmark_heavy.tflite"
sha256sum "$scratch/pose_landmark_heavy.tflite"
qvm put stillwatch-g4-1 "$scratch/pose_landmark_heavy.tflite" /tmp/e1-c5b
qvm sudo stillwatch-g4-1 cp /tmp/e1-c5b/pose_landmark_heavy.tflite "$mp/pose_landmark/pose_landmark_heavy.tflite"
qvm ssh stillwatch-g4-1 sha256sum "$mp/pose_landmark/pose_landmark_heavy.tflite"
bash "$e/run_guest.sh" labels heavy "$base" clips "$scratch/labels-heavy"
qvm get stillwatch-g4-1 /tmp/e1-c5b/points.tar.gz "$scratch/labels-heavy"
tar -xzf "$scratch/labels-heavy/points.tar.gz" -C "$scratch/labels-heavy"
PYTHONDONTWRITEBYTECODE=1 python3 "$e/report_scores.py" clips "$scratch/labels-heavy" | tee "$scratch/labels-heavy/scores.md"
qvm down stillwatch-g4-1
qvm list | grep stillwatch-g4
```

| Model file | Bytes | SHA256 |
| --- | ---: | --- |
| `pose_landmark_full.tflite` | 6,440,512 | `e9a5c5cb17f736fafd4c2ec1da3b3d331d6edbe8a0d32395855aeb2cdfd64b9f` |
| `pose_detection.tflite` | 2,959,046 | `9ba9dd3d42efaaba86b4ff0122b06f29c4122e756b329d89dca1e297fd8f866c` |
| `pose_landmark_heavy.tflite` | 27,709,200 | `59e42d71bcd44cbdbabc419f0ff76686595fd265419566bd4009ef703ea8e1fe` |

The WSL helper returned code 1 after the Heavy probe printed all 20 clip lines. Its log read ``syntax error near unexpected token `sys.argv[1]'``. The probe had written the archive. The separate copy and unpack commands recovered all 20 point files. Scoring checked each file against its frame count.

## What I saw

The gate matches C5. Each clip needs a pose in at least 90% of the frames with a visible label. Mean error across the visible body joints in found frames must be under 10% of the person's estimated height. The scorer uses the same 12 body joints and height estimate as C5. It applies the gate before rounding.

| Try | Found / in view | Clips passed |
| --- | ---: | ---: |
| Label crop, Full | 2,233 / 2,490 | 13 / 20 |
| Empty room crop, Full | 2,395 / 2,490 | 12 / 20 |
| Full detector on 2× upscaled frames | 666 / 2,490 | 0 / 20 |
| Fresh 1280 by 720 render, Full | 1,759 / 2,490 | 0 / 20 |
| Label crop, Heavy | 2,384 / 2,490 | 15 / 20 |

[Clip output from the probe](E1-C5b/trials.log).

### 1. Label crop and Full

| Clip | Found % | Error % | Gate |
| --- | ---: | ---: | --- |
| `stand_day` | 100.00 | 3.07 | PASS |
| `stand_evening` | 100.00 | 3.29 | PASS |
| `walk_day` | 87.50 | 4.06 | FAIL |
| `walk_evening` | 100.00 | 6.62 | PASS |
| `sit_sofa_day` | 100.00 | 4.28 | PASS |
| `sit_sofa_evening` | 100.00 | 4.99 | PASS |
| `stand_up_day` | 75.83 | 8.57 | FAIL |
| `sip_day` | 78.33 | 5.38 | FAIL |
| `sip_evening` | 80.83 | 23.67 | FAIL |
| `lie_bed_day` | 60.00 | 5.92 | FAIL |
| `lie_sofa_evening` | 100.00 | 6.56 | PASS |
| `pick_up_day` | 100.00 | 4.79 | PASS |
| `fall_forward` | 100.00 | 17.29 | FAIL |
| `fall_backward` | 100.00 | 5.06 | PASS |
| `fall_side` | 100.00 | 4.22 | PASS |
| `chair_slide` | 100.00 | 3.68 | PASS |
| `fall_still` | 100.00 | 5.80 | PASS |
| `fall_get_up` | 100.00 | 3.63 | PASS |
| `sofa_occlusion` | 3.33 | 74.18 | FAIL |
| `far_side` | 100.00 | 2.17 | PASS |

```text
SCORED clips=20 frames=2490 in_view=2490 found=2233 passed=13 mean_clip_error=9.86
```

### 2a. Empty room crop and Full

| Clip | Found % | Error % | Gate |
| --- | ---: | ---: | --- |
| `stand_day` | 100.00 | 3.20 | PASS |
| `stand_evening` | 100.00 | 3.24 | PASS |
| `walk_day` | 99.17 | 5.65 | PASS |
| `walk_evening` | 85.83 | 5.34 | FAIL |
| `sit_sofa_day` | 100.00 | 4.35 | PASS |
| `sit_sofa_evening` | 100.00 | 4.97 | PASS |
| `stand_up_day` | 100.00 | 5.99 | PASS |
| `sip_day` | 71.67 | 64.38 | FAIL |
| `sip_evening` | 85.83 | 38.80 | FAIL |
| `lie_bed_day` | 98.33 | 13.40 | FAIL |
| `lie_sofa_evening` | 98.33 | 50.31 | FAIL |
| `pick_up_day` | 97.50 | 17.60 | FAIL |
| `fall_forward` | 100.00 | 13.80 | FAIL |
| `fall_backward` | 100.00 | 4.73 | PASS |
| `fall_side` | 100.00 | 4.48 | PASS |
| `chair_slide` | 100.00 | 3.56 | PASS |
| `fall_still` | 100.00 | 6.46 | PASS |
| `fall_get_up` | 100.00 | 3.64 | PASS |
| `sofa_occlusion` | 84.17 | 84.03 | FAIL |
| `far_side` | 100.00 | 2.11 | PASS |

```text
SCORED clips=20 frames=2490 in_view=2490 found=2395 passed=12 mean_clip_error=17.00
```

### 2b. Full detector on 2× upscaled frames

| Clip | Found % | Error % | Gate |
| --- | ---: | ---: | --- |
| `stand_day` | 0.00 | n/a | FAIL |
| `stand_evening` | 0.00 | n/a | FAIL |
| `walk_day` | 15.00 | 44.34 | FAIL |
| `walk_evening` | 37.50 | 48.17 | FAIL |
| `sit_sofa_day` | 0.83 | 23.83 | FAIL |
| `sit_sofa_evening` | 0.00 | n/a | FAIL |
| `stand_up_day` | 0.00 | n/a | FAIL |
| `sip_day` | 37.50 | 67.03 | FAIL |
| `sip_evening` | 72.50 | 67.37 | FAIL |
| `lie_bed_day` | 0.00 | n/a | FAIL |
| `lie_sofa_evening` | 45.83 | 48.48 | FAIL |
| `pick_up_day` | 7.50 | 47.31 | FAIL |
| `fall_forward` | 72.59 | 63.92 | FAIL |
| `fall_backward` | 4.44 | 51.66 | FAIL |
| `fall_side` | 72.59 | 76.71 | FAIL |
| `chair_slide` | 0.00 | n/a | FAIL |
| `fall_still` | 68.15 | 36.01 | FAIL |
| `fall_get_up` | 28.15 | 42.85 | FAIL |
| `sofa_occlusion` | 0.00 | n/a | FAIL |
| `far_side` | 61.67 | 119.23 | FAIL |

```text
SCORED clips=20 frames=2490 in_view=2490 found=666 passed=0 mean_clip_error=56.68
```

### 3. Fresh 1280 by 720 render and Full

| Clip | Found % | Error % | Gate |
| --- | ---: | ---: | --- |
| `stand_day` | 100.00 | 27.03 | FAIL |
| `stand_evening` | 99.17 | 16.60 | FAIL |
| `walk_day` | 81.67 | 13.98 | FAIL |
| `walk_evening` | 83.33 | 33.18 | FAIL |
| `sit_sofa_day` | 74.17 | 2.77 | FAIL |
| `sit_sofa_evening` | 73.33 | 24.16 | FAIL |
| `stand_up_day` | 95.00 | 19.16 | FAIL |
| `sip_day` | 36.67 | 59.94 | FAIL |
| `sip_evening` | 31.67 | 55.49 | FAIL |
| `lie_bed_day` | 48.33 | 273.11 | FAIL |
| `lie_sofa_evening` | 79.17 | 5.95 | FAIL |
| `pick_up_day` | 72.50 | 28.70 | FAIL |
| `fall_forward` | 17.78 | 61.95 | FAIL |
| `fall_backward` | 99.26 | 15.94 | FAIL |
| `fall_side` | 100.00 | 11.61 | FAIL |
| `chair_slide` | 32.59 | 135.27 | FAIL |
| `fall_still` | 87.41 | 12.85 | FAIL |
| `fall_get_up` | 74.07 | 23.02 | FAIL |
| `sofa_occlusion` | 70.00 | 79.31 | FAIL |
| `far_side` | 58.33 | 78.63 | FAIL |

```text
RENDER 20/20 far_side frames=120 size=1280x720
SCORED clips=20 frames=2490 in_view=2490 found=1759 passed=0 mean_clip_error=48.93
```

### 4. Label crop and Heavy

| Clip | Found % | Error % | Gate |
| --- | ---: | ---: | --- |
| `stand_day` | 100.00 | 2.45 | PASS |
| `stand_evening` | 100.00 | 2.30 | PASS |
| `walk_day` | 100.00 | 3.27 | PASS |
| `walk_evening` | 100.00 | 3.95 | PASS |
| `sit_sofa_day` | 100.00 | 3.60 | PASS |
| `sit_sofa_evening` | 100.00 | 3.96 | PASS |
| `stand_up_day` | 76.67 | 5.98 | FAIL |
| `sip_day` | 84.17 | 3.89 | FAIL |
| `sip_evening` | 84.17 | 4.15 | FAIL |
| `lie_bed_day` | 66.67 | 7.31 | FAIL |
| `lie_sofa_evening` | 100.00 | 5.88 | PASS |
| `pick_up_day` | 100.00 | 4.41 | PASS |
| `fall_forward` | 100.00 | 21.53 | FAIL |
| `fall_backward` | 100.00 | 3.08 | PASS |
| `fall_side` | 100.00 | 4.44 | PASS |
| `chair_slide` | 100.00 | 3.19 | PASS |
| `fall_still` | 100.00 | 6.09 | PASS |
| `fall_get_up` | 100.00 | 3.38 | PASS |
| `sofa_occlusion` | 100.00 | 0.98 | PASS |
| `far_side` | 100.00 | 2.00 | PASS |

```text
SCORED clips=20 frames=2490 in_view=2490 found=2384 passed=15 mean_clip_error=4.79
```

## Numbers

The highest scoring trial and the strongest trial without joint labels both ran above 5 frames per second on the guest with four virtual CPUs. The probe timed crop selection, resizing, pose work and point mapping. It read each image before starting the frame timer. The slowest clip figure is its average across the clip.

| Trial | Frames | Probe seconds | Frames per second | Slowest clip average |
| --- | ---: | ---: | ---: | ---: |
| Label crop, Heavy | 2,490 | 127.580 | 19.52 | 8.40 |
| Empty room crop, Full | 2,490 | 55.150 | 45.15 | 21.15 |

```text
stillwatch-g4-1       inactive 22270
```

## What this means for the build

No input and model pair cleared the clip gate. The label crop and Heavy had the most passes. It used the known joint positions. It missed the detection gate on `stand_up_day`, both sipping clips, and `lie_bed_day`. Its `fall_forward` error was 21.53%.

The empty room crop with 1.5 times padding and Full found a pose in 96.18% of frames. It used one reference for each known light setup. Both sipping clips and `sofa_occlusion` still had mean errors above 38%. The crop helps with small people in this room. It changes both apparent body size and the amount of room clutter.

Use the plan's fallback. Try a more realistic person model or filmed clips with the person's consent. Apply the same clip gate before relying on the vision part for posture or falls.
