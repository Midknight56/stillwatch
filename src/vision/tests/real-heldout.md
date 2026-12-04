# Held out scores on real clips (4 December 2026)

The split is fixed in `real-split.md`. Nothing on this page was used to pick a rule or a value.
Each round was committed before its held out run, and each held out run was done once.

## GMDCSA24 Subjects 3 and 4 (80 clips: 38 falls, 42 daily activity)

| Code | Falls found | False alarms | Posture right on labelled frames |
| --- | --- | --- | --- |
| Before any change | 1 of 38 | 0 of 42 | 1,636 of 6,048 |
| Round 1, commit b01975c (motion rule) | 24 of 38 | 5 of 42 | 1,637 of 6,048 |
| Round 2, commit 1e4b613 (posture from whole picture points, bad fit skip) | 20 of 38 | 5 of 42 | 5,101 of 6,048 |
| Round 3, commit e912241 (one report per fall, no motion fall on a bed or sofa) | 17 of 38 | 1 of 42 | 5,101 of 6,048 |

Round 3 is the shipped code. It finds 17 of 38 held out falls, so it still misses more than half of
them. The scripted T3 clips (6 of 6 falls, 0 false alarms) are much easier than these real clips.
One fall clip in Subject 4 has no time span in the dataset and stays in the total with no hit.

Files: `real-heldout-before.txt` (before), `real-heldout-after.txt` (round 3). Rounds 1 and 2 are
summed from runs saved outside the repo; their totals are the lines above.

## Pexels stock clips (8 clips, `film/stock/labels.json`)

| Code | Falls found | False alarms | Person on the floor the whole clip |
| --- | --- | --- | --- |
| Before any change | 0 of 1 | 0 of 6 | 0 of 2 alerted |
| Round 3 | 1 of 1 | 0 of 6 | 1 of 2 alerted |

There is only one fall among the stock clips, so this table shows that the film's fall is a real
result, not a score. Files: `film/stock/t3-stock-before.txt`, `film/stock/t3-stock-after.txt`.
The scorer is `tests/target/t3-stock.sh`. Each stock clip has no empty room picture, so its room
background is the median of 15 frames and it has no furniture zones.
