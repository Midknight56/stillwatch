# Stillwatch

Stillwatch spots a possible fall at home, asks if the person is OK and alerts family if they need help or give no answer.
<!-- 121 characters -->

## Judging criteria at a glance

**Technological Implementation.** The guard keeps its own countdown and sent family alerts on schedule through 600 forced restarts on each image. [Check it](../../evidence/gate-20261203-163441.md)

**Design.** Family can mark an alert OK on a phone. The setup page saves contacts, room zones, quiet hours and waits. The check delivered 1 email to the local inbox when nobody replied. [Check it](../../evidence/gate-20261203-163441.md)

**Potential Impact.** An older person who falls may be unable to reach a phone. WHO estimates about 842,000 deaths from falls worldwide in 2023, and about 71% of them were adults aged 60 or older ([WHO fact sheet](https://www.who.int/news-room/fact-sheets/detail/falls), [quote](../../evidence/sources.md)). Stillwatch asks them if they are OK and can alert their family. In a study of people over 90, 30% of those who fell lay on the floor for an hour or more ([BMJ study](https://www.bmj.com/content/337/bmj.a2227), [quote](../../evidence/sources.md)). In T9, on a QEMU test machine, the family alert reached the local relay 100 of 100 times within 5,750 ms ([T9 lines](../../evidence/t9-gate-20261203-1634.txt)). It detected all 6 scripted falls. [Check it](../../src/vision/tests/t3-d3-try-2.txt)

**Innovation & AI Creativity.** Body pose and room zones help tell a fall from a rest on a bed or sofa. Vision reports what it sees and the guard makes the alert decision. In the newest full release test on QEMU test machines, the Stillwatch countdown error was 1 ms at the 99th percentile and 22 ms at worst over 1,000 falls, with 3 active test guests at the start and 4 at the end. [Check it](../../evidence/t8-gate-20261203-1634.txt)

## In short

Stillwatch is a home fall check and family alert for QNX 8.0 ([README.md](../../README.md)). It asks the person if they are OK after a possible fall. Family can acknowledge the alert from a phone.

## What it does

The camera and vision parts keep the video inside the home. The family page shows the newest camera picture with the body points vision found, the alert and its history. It receives no video and no speech recordings. [Privacy](../../PRIVACY.md)

If the person asks for help or gives no answer, the guard alerts family. If family gives no reply, it alerts the emergency contact they chose. [Design](../../DESIGN.md)

The [scene guide](../../film/README.md) lists what each part of the film shows.

## How it was built

The QNX resource manager gives the guard local paths for reading alerts and writing replies. A timer sends a pulse to the guard when a wait ends. See [guard.c](../../src/guard/qnx/guard.c).

The system launch monitor starts and restarts parts. See [start.sh](../../launcher/start.sh). The secure image assigns each part a role with its own permissions. See [roles.policy](../../policy/roles.policy).

The camera puts its newest frame in shared memory for local vision. See [camera.c](../../src/camera/camera.c). The QNX C compiler, qcc, builds the guest programs. See [Makefile](../../Makefile).

## Challenges

A new vision report could move the time used by the setup check during an open incident. We changed the check to measure the saved wait from the fall record. The restart checks then passed on both images. [Quiet run](../../evidence/t6-quiet-slot.md)

Cup use in evening light was the weakest vision case. Vision scored it correctly in 21 of 33 frames. The clips came from a virtual room. We used no footage from real homes. [Vision scores](../../src/vision/tests/t3-d3-try-2.txt)

The phone delivery check used a local inbox. The secure restart check used a fixed pose result, and the countdown result above covers the falls that met the vision load target. [Limits](../../README.md#honest-limits)

## What we learned

The guard can finish a check even while another part restarts. A saved incident and a guard owned countdown kept alerts moving through forced restarts. [Quiet run](../../evidence/t6-quiet-slot.md)

## What is next

Check vision with real room footage gathered with consent. Include dim light, partly hidden bodies and common ways to sit or rest. Check alert delivery on family phones outside the local setup.

## Built with

- QNX
- C
- Python
- HTML
- JavaScript

## Upstream project URL

N/A. Stillwatch is an original project, not a port.

## Pull request URL

Pull request URL: N/A until opened

## Codelab

[A guard process that still calls for help when the AI dies](../../codelab/a-guard-process-that-still-calls-for-help-when-the-ai-dies/a-guard-process-that-still-calls-for-help-when-the-ai-dies.md)

## Video guide

[Watch the 69 second film](../../evidence/film/stillwatch.mp4)
