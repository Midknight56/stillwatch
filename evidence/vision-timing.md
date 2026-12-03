# Vision timing on a loaded PC (3 Dec 2026)

These runs measure how long live vision takes, not the guard. The guard's own deadline numbers are in T6 and T8.

## Vision back after a guard restart (T6 stock, live vision, 10 trials per part)

| Run | Active test machines on the PC | Vision back after the guard returned | Run result |
| --- | --- | --- | --- |
| 1 | 9 | 12,458 ms | Failed: the guard asked on its own after the quiet wait, see below |
| 2 | 9 | 5,663 ms | Passed |
| 3 | 9 | 6,238 ms | Passed |

Worst: 12,458 ms. In run 1 vision was silent past the quiet wait, so the guard opened its own check
(state UNCERTAIN, timeout, CHECKING). That is the designed behaviour. The test now answers that check
before it times the saved answer wait.

## Fall marker taken (T8)

Time from the test writing the fall marker until vision took it, 4 guests, 1,048 falls. The PC had 8 active test
machines at the start and 5 at the end.

| Guest | Falls | Median | 99th percentile | Highest |
| --- | --- | --- | --- | --- |
| 1 | 264 | 69 ms | 278 ms | 289 ms |
| 2 | 263 | 68 ms | 309 ms | 657 ms |
| 3 | 261 | 65 ms | 522 ms | 605 ms |
| 4 | 260 | 68 ms | 179 ms | 245 ms |

Worst: 657 ms. In the single run gate of the same night, with 7 to 12 active machines, two guests went past the
old 1,000 ms wait. The same run's guard countdown error stayed at 18 ms or less against the 100 ms limit, and the
1,000 counted falls stayed at 13 ms or less.

## Test waits set from these numbers

| Wait | Old | New | Why |
| --- | --- | --- | --- |
| T6 vision back after a guard restart | 12 s | 25 s | About twice the worst, 12,458 ms |
| T8 fall marker taken | 1,000 ms | 3,000 ms | About four times the worst, 657 ms, after a run past 1,000 ms at 12 machines |

These waits only cover vision. The guard deadline limits did not change.
