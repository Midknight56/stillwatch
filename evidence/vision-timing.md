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

Pending.
