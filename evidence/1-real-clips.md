# Real filmed clips (GMDCSA24)

Source: [GMDCSA24](https://github.com/ekramalam/GMDCSA24-A-Dataset-for-Human-Fall-Detection-in-Videos), MIT licence, commit 5abac7693229900cf80f722e878fbb119211fc1c.
No clip, frame or still from it is in this repository. The vision rules were not tuned on these clips.

| Clips | Falls found | False alarms | Unknown frames |
|---|---:|---:|---:|
| All 160 | 7 of 79 | 0 of 81 | 13,861 of 19,390 |
| Dim light | 0 of 17 | 0 of 30 | 4,702 of 6,648 |
| Partly hidden | 2 of 9 | none | 514 of 721 |

One fall clip had no labelled time span and stays in the total with no hit. Raw results: [full scores](../src/vision/tests/t3-real.txt), [per clip results](../src/vision/tests/t3-real.csv).

Rooms with a real empty frame did not score better: 0 of 16 falls, with 5,020 of 5,968 frames unknown. Most of them are the dark rooms. These two numbers are sums of the per clip rows for the rooms marked "empty frame" in the full scores.

## Run it

To score GMDCSA24 in Ubuntu, keep the videos outside this checkout and set `dataset` to their folder. The scorer runs on the host because it can call the same pose and report code as T3 directly.

```bash
python3 -m venv /tmp/stillwatch-real
/tmp/stillwatch-real/bin/pip install mediapipe==0.10.21 numpy==1.26.4 Pillow==11.3.0
SW_T3_REAL_PYTHON=/tmp/stillwatch-real/bin/python \
    bash tests/target/t3-real.sh "$dataset" /tmp/stillwatch-real.csv
```
