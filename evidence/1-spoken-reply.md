Pass: 10 of 10 runs, the recorded reply closes the matching incident with Answer FINE before the 10 s answer
deadline, the family page returns to Normal with no tap. Any run at or over 10 s, or a missing FINE, fails.

The pass rule was committed first in `92d4d05`. The proof used the T4 clip `f02.wav`, “I'm okay.”
It is a recorded reply played into the guest, not a live microphone. The proof placed the WAV file
under each open incident number. It used a temporary copy of the existing clip.

The setup page saved 10 in **Answer wait in seconds** and showed 10 again after reload. The guard reads
the saved value when it starts. The first test started it too early and measured a 15,000 ms wait.
The proof now starts the guard after the page confirms the save.

The guard accepts FINE and records the close as one state change. Both times use that same stamp.
Deadline margin is the saved deadline minus the close stamp. All timings are for Stillwatch.

The test runs on `stillwatch-g16`. The setup and family pages run in a browser with no window.
The film option stays off by default. The film test suite passed with the option unset.

See the [first test output](1-spoken-reply/before.txt), the [proof log](1-spoken-reply/after.txt),
and the [film test output](1-spoken-reply/film-tests.txt).

All 10 recorded replies closed the matching incident before its deadline. The family page returned to Normal for every run and sent zero answer posts. The tightest margin was 1,121 ms.

| Run | Rename to FINE (ms) | Rename to close (ms) | Deadline margin (ms) |
| --- | ---: | ---: | ---: |
| 1 | 6016 | 6016 | 3231 |
| 2 | 6558 | 6558 | 2679 |
| 3 | 6730 | 6730 | 2514 |
| 4 | 5885 | 5885 | 3359 |
| 5 | 5517 | 5517 | 3720 |
| 6 | 6258 | 6258 | 2981 |
| 7 | 6056 | 6056 | 3182 |
| 8 | 6142 | 6142 | 3096 |
| 9 | 6169 | 6169 | 3068 |
| 10 | 8118 | 8118 | 1121 |
| Median | 6155.5 | 6155.5 | 3082 |
| Highest | 8118 | 8118 | 3720 |
