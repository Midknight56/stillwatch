# Motion fall tuning on real clips (4 December 2026)

The split is fixed in `real-split.md`. Only GMDCSA24 Subjects 1 and 2 were used to pick the rule and its values.

## The rule (`MotionFall` in `src/vision/pose_vision.py`)

Vision now also runs the pose model on the whole picture on every frame. The body points come from the room crop when it finds the torso, and from the whole picture when it does not. A fall is reported when:

1. the torso was upright (under 35 degrees from vertical) within the last 2 seconds,
2. the torso is now flat (over 60 degrees from vertical),
3. the hips dropped by at least 0.3 torso lengths since that upright frame, and
4. it stays flat for 0.5 seconds.

It reports once and arms again after 1 second upright. A torso more than 135 degrees from vertical (shoulders far below the hips) is a bad body fit and is skipped; this came from a false alarm in tuning clip Subject 2 ADL 16. The older floor fall rule still runs beside it. One fall gives one report: when either rule reports, the other waits until the person is up again. The motion rule does not report when the body rests in a bed or sofa zone of the room setup.

## Posture when the room rules give none (`whole_posture`)

When the room rules report no posture and the whole picture finds the torso with at least 60% confidence, posture comes from the body points: lying when the torso is over 60 degrees from vertical; when it is under 45 degrees, standing if a thigh is within 25 degrees of straight down, otherwise sitting. A grid over upright 30 to 50, flat 55 to 65 and thigh 20 to 55 degrees ran on the tuning labels. Sharper thigh values (20) scored a little higher but sat at the grid edge, so 25 was kept.

## How the values were picked

A grid over 216 settings ran on points saved from the tuning clips: upright 25, 30, 35 degrees; flat 50, 60, 70; drop 0.3, 0.5, 0.7, 0.9 torso lengths; window 1.5, 2, 3 seconds; hold 0.5, 1, 1.5 seconds. A second grid checked the area around the best values. Many neighbours score 34 or 35 falls with 0 false alarms. The chosen values sit inside that flat area, not at its edge.

## Tuning set result (end to end with `tests/target/t3-real.sh --subjects 1,2`)

| | Falls found | False alarms |
| --- | --- | --- |
| Before | 6 of 41 | 0 of 39 |
| Round 1 | 35 of 41 | 0 of 39 |
| Round 2 | 35 of 41 | 0 of 39 |
| Round 3 | 34 of 41 | 0 of 39 |

Posture on labelled tuning frames: 1,821 of 5,616 right before, 4,630 of 5,616 after.

Full output: `real-tuning-after.txt`. Round 1 (commit b01975c) added the motion rule only; the held out set was scored once after it. Round 2 added the posture fallback and the bad fit skip, again tuned only on Subjects 1 and 2, and the held out set was scored once more after that commit. Round 3 came from the scripted T3 clips, run on the host with the T3 guest scorer: round 2 reported some falls twice and reported a fall on the evening sofa clip (5 false alarms, `t3-host-before.txt` is the old code and passes with 0). Round 3 gives one report per fall and skips bed and sofa zones; the scripted clips pass again with 6 of 6 falls and 0 false alarms (`t3-host-after.txt`). The held out set was scored once more after the round 3 commit. All held out results are in `real-heldout.md`.
