# T6 in the quiet slot (2 Dec 2026, 8:04 to 8:13 PM)

Main at `8eff7b0` (setup check measured from the fall record). One run at a time. 0 other active test machines.

```text
== Stillwatch T6 stock, 08:04 PM, active guests 0
PASS camera restarts 100 of 100
PASS vision restarts 100 of 100
PASS guard restarts 100 of 100
PASS voice restarts 100 of 100
PASS notify restarts 100 of 100
PASS web restarts 100 of 100
PASS 600 distinct incidents, family alerts and preserved deadlines
PASS T6 test machine is down
T6 stock exit 0, active guests 0
== Stillwatch base policy, 08:09 PM
base policy 10776 bytes at <temporary folder>/base.policy
== Stillwatch T6 secure, 08:09 PM, active guests 0
PASS camera restarts 100 of 100
PASS vision restarts 100 of 100
PASS guard restarts 100 of 100
PASS voice restarts 100 of 100
PASS notify restarts 100 of 100
PASS web restarts 100 of 100
PASS 600 distinct incidents, family alerts and preserved deadlines
PASS T6 test machine is down
T6 secure exit 0
== done 08:13 PM, active guests 0
no active lead machines
```

The setup check (the saved 7 second answer wait reaches the release guard) runs first in `tests/target/t6-matrix.py` and stops the run on failure. Both runs reached all 600 trials and exited 0.
