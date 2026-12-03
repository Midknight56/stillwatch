# First checks: entry 1, Stillwatch

Joined by the project lead. Each row links the full report.

| Check | Result | What it means for the build | Report |
| --- | --- | --- | --- |
| C1 pose speed | PASS. Body found in 100 of 100 frames. 57 frames a second at 640 x 480 on 4 CPUs. | Packaged MediaPipe Full pose model is fast enough. | [E1-C1](first-checks/E1-C1.md) |
| C2 camera stream | PASS. 3,000 of 3,000 frames in order over four 60 second runs, 640 x 480 and 1280 x 720, 10 and 15 frames a second. Worst arrival drift 77 ms. | The guest reads a host camera server at `10.0.2.2`. Use the C2 reader and server as the start of package 1-C. No FFmpeg needed. | [E1-C2](first-checks/E1-C2.md) |
| C3 vision has no network | PASS. A loaded policy denied `socket()` to `vision`. The system log named the same process. | Keep the policy for `vision`, `send` and `guard`. Boot image: `mkqnximage --secpol=secure --policy=<file>`. Stock image fallback: drop `network/jailroot`. | [E1-C3](first-checks/E1-C3.md) |
| C4 spoken answers | PASS. 19 of 20 replies right. 4 of 4 silence and noise clips gave NONE. | whisper.cpp tiny English is enough. A missed reply counts as no answer, so the guard still alerts. | [E1-C4](first-checks/E1-C4.md) |
| C5 pose on our rendered person | FAIL. Body found in 829 of 2,490 frames; 0 of 20 clips met 90 %. The person is about 100 pixels tall. | Fallback probe C5b running: crop then pose, bigger frames, heavy model. Plan fallback after that: a more real person model, or filmed clips with consent. | [E1-C5](first-checks/E1-C5.md) |
| C5b pose on a small person | Empty room crop (background difference, pad 1.5 x) with the Full model: body found in 2,395 of 2,490 frames (96 %); 12 of 20 clips under 10 % joint error; 45 frames a second on 4 CPUs. Bigger frames alone: 0 of 20. Label crop with Heavy: 15 of 20, 19.5 frames a second. Misses: cup to face, lying on bed and sofa, half hidden behind the sofa. | LEAD DECISION (2 Dec, about 12:35 PM): the plan's C5 pass is "key points on the body", met with the crop. The 10 % joint limit was the lead's stricter add on. The vision part uses the empty room crop with the Full model. Test T3 (posture named right, falls found, bed and sofa not alarmed) is the real gate. If T3 fails, use the plan's fallback: a more real person model, then filmed clips with consent. | [E1-C5b](first-checks/E1-C5b.md) |
| C6 restart by SLM | PASS. SLM restarted the probe after 20 of 20 kills, no image rebuild. | Use SLM for restarts. | [E1-C6](first-checks/E1-C6.md) |
