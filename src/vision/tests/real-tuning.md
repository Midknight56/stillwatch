# Motion fall tuning on real clips (4 December 2026)

The split is fixed in `real-split.md`. Only GMDCSA24 Subjects 1 and 2 were used to pick the rule and its values.

## The rule (`MotionFall` in `src/vision/pose_vision.py`)

Vision now also runs the pose model on the whole picture on every frame. The body points come from the room crop when it finds the torso, and from the whole picture when it does not. A fall is reported when:

1. the torso was upright (under 35 degrees from vertical) within the last 2 seconds,
2. the torso is now flat (over 60 degrees from vertical),
3. the hips dropped by at least 0.3 torso lengths since that upright frame, and
4. it stays flat for 0.5 seconds.

It reports once and arms again after 1 second upright. The older floor fall rule still runs beside it.

## How the values were picked

A grid over 216 settings ran on points saved from the tuning clips: upright 25, 30, 35 degrees; flat 50, 60, 70; drop 0.3, 0.5, 0.7, 0.9 torso lengths; window 1.5, 2, 3 seconds; hold 0.5, 1, 1.5 seconds. A second grid checked the area around the best values. Many neighbours score 34 or 35 falls with 0 false alarms. The chosen values sit inside that flat area, not at its edge.

## Tuning set result (end to end with `tests/target/t3-real.sh --subjects 1,2`)

| | Falls found | False alarms |
| --- | --- | --- |
| Before | 6 of 41 | 0 of 39 |
| After | 35 of 41 | 0 of 39 |

Full output: `real-tuning-after.txt`. The held out set was scored once, after this file and the code were committed.
