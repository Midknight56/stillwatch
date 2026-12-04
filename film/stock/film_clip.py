# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Score one film clip with the same vision code and settings as the stock test (t3_stock.py).

The film clip is not part of the held out stock score, so it is scored on its own here.
  python3 film/stock/film_clip.py CLIPS REPORTS CLIP_ID FALL_START FALL_END
writes REPORTS/CLIP_ID.csv in the same format as the stock test.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/vision/tests"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/vision"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/common"))

if __name__ == "__main__":
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    from t3_stock import score_clip
    clips, reports, clip_id, start, end = sys.argv[1:]
    out = Path(reports)
    out.mkdir(parents=True, exist_ok=True)
    clip = {"id": clip_id, "kind": "Fall", "fall": [float(start), float(end)]}
    name, kind, verdict, falls, lying, found, frames = score_clip((clip, Path(clips) / clip_id / "clip.mp4", out))
    print(f"{name}: {verdict}; fall reports at ms {falls or 'none'}; body posture found {found}/{frames} frames, lying {lying}")
