# Real clip split for vision changes (fixed 4 December 2026, before any change)

Vision is tuned only on the tuning set. The held out set is scored before and after each change and is never used to pick a rule, a threshold or a weight. The split is by person, so no person or room in the held out set is seen during tuning.

| Set | Clips | Use |
| --- | --- | --- |
| Tuning | GMDCSA24 Subject 1 and Subject 2: 80 clips (41 falls, 39 daily activity) | Change and check rules here only |
| Held out | GMDCSA24 Subject 3 and Subject 4: 80 clips (38 falls, 42 daily activity) | Score before and after, never tune |
| Held out | Free stock clips listed in `film/stock/LICENCES.md` | Score before and after, never tune; the film uses only these |

Counts come from the dataset's own label files (`ADL.csv` and `Fall.csv` in each subject folder). The scorer is `tests/target/t3-real.sh`. Its `--subjects` option picks one set.
