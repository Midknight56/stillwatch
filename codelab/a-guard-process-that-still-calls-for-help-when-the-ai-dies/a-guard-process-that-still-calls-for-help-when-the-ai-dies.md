summary: Build Stillwatch and check that the guard keeps an alert deadline when vision stops.
id: a-guard-process-that-still-calls-for-help-when-the-ai-dies
categories: systems, safety
tags: intermediate, watchdog, recovery
status: Published
published: 2026-12-02
authors: Adrian Ferguson

# A guard process that still calls for help when the AI dies

## Build Stillwatch

Duration: 02:00

Stillwatch is a home fall check and family alert for QNX 8.0. Vision reports a fall. A separate guard asks if the person is OK and keeps the deadline for an answer.

Use [the build setup](../../README.md#run-it) to install Ubuntu 24.04 in WSL, the software kit and the Quick Start image. Install the listed Ubuntu packages before starting. For the clip step, install Blender 5.2 on Windows. The guest needs access to its package feed for the vision package.

In a WSL shell on a Windows drive, set `repository` to the Git URL of this repo. Use the same shell for all steps. The image folder must contain `ifs.bin` and `disk-qemu`. Change `QVM_IMG` if your image is elsewhere.

```bash
git clone --branch main --single-branch "$repository" stillwatch
cd stillwatch
export QVM_IMG="$HOME/qsti/qemu/output"
source ~/qnx800/qnxsdp-env.sh
./scripts/build.sh
make -C tests/host test
```

```text
[Earlier output omitted.]
PASS open alert ignores another fall
[Test output omitted.]
OK
```
<!-- output from evidence/foundation/host-after.txt; rerun after the window -->

## Watch the guard ask and alert

Duration: 01:30

Run [the basic check](../../tests/target/t0-skeleton.sh) to build confidence in the whole path. It starts one guest, copies the parts into it and plays a short script of two camera frames. The first typed report shows a person standing. The second shows them lying down. The check closes the guest when it ends. If all guest slots are full, wait a minute and retry.

Pick unused guest names in the form shown. Each check runs one guest at a time with no window or speaker output.

```bash
SW_TEST_MACHINE=stillwatch-g1 bash tests/target/t0-skeleton.sh
```

```text
[Install output omitted.]
report 2 LYING
state 2 CHECKING
state 2 ALERT_FAMILY
alert 2 FAMILY
PASS two frames, one fall, one family alert
```
<!-- output from evidence/foundation/t0-after.txt; rerun after the window -->

`CHECKING` starts the answer wait. When no answer arrives, `ALERT_FAMILY` opens the alert. The same incident number appears on both states and on the alert.

## Check vision on a fall clip

Duration: 05:00

The [clip check](../../tests/target/t3-vision.sh) runs vision on known frames. It scores the fall against the saved labels. Render the clips and room pictures before running it. Use `STILLWATCH_BLENDER` if Blender is installed at a different path.

```bash
sim/render_all.sh
python3 sim/test_labels.py
blender=${STILLWATCH_BLENDER:-/mnt/c/Program Files/Blender Foundation/Blender 5.2/blender.exe}
mkdir -p clips/out/empty
"$blender" -b -t 4 --factory-startup --python-exit-code 1 \
    --python "$(wslpath -m "$PWD/evidence/first-checks/E1-C5b/render.py")" -- \
    --output "$(wslpath -m "$PWD/clips/out/empty")" \
    --assets "$(wslpath -m "$PWD/sim/assets")" --empty
SW_TEST_MACHINE=stillwatch-g2 bash tests/target/t3-vision.sh
```

```text
[Earlier output omitted.]
fall_forward body=135/135 unknown=1 falls=1/1 false=0 STANDING=41/41 LYING=78/78 NO_OBJECT=119/119
[Other clip scores omitted.]
T3 passed
```
<!-- output from src/vision/tests/t3-d3-try-2.txt; rerun after the window -->

`falls=1/1` means vision saw the one labelled fall in that clip. The next step uses a fake camera with generated frames and sends a fall record to the guard directly. That lets the check stop vision at a known point in the countdown.

## Save the answer wait and stop vision during it

Duration: 06:00

The [recovery check](../../tests/target/t6-recovery.sh) starts the fake camera and deploys Stillwatch in one guest. The check sends the same save request as the setup page, sets the answer wait to seven seconds, and confirms that the guard uses that wait after it reloads its settings.

The first vision trial sends a fall record and waits for `CHECKING`. It kills vision while the countdown is open. It checks that the same incident and deadline survive the restart. It then waits without sending an answer. The guard must reach the family alert at or after its saved deadline, within the check's wait limit. A local receiver records the alert request. It sends no email.

```bash
env SW_TEST_MACHINE=stillwatch-g3 SW_T6_MODE=stock SW_T6_POSE=live SW_T6_TRIALS=100 \
    bash tests/target/t6-recovery.sh
```

```text
[Earlier output omitted.]
PASS release guard used the seven second answer wait saved through web setup
```
<!-- output from evidence/gate-20261202-182208.md; rerun after the window -->

```text
[Other trials omitted.]
TRIAL vision 1 incident 101 family 1
[Other trials omitted.]
PASS vision restarts 100 of 100
[Other trials omitted.]
PASS 600 distinct incidents, family alerts and preserved deadlines
PASS T6 test machine is down
```
<!-- output from tests/target/t6-after-stock.txt; rerun after the window -->

## Read the alert in the local inbox

Duration: 02:00

The [settings check](../../tests/target/t-settings.sh) uses a separate guest to test mail delivery. It saves a test address and a five second answer wait. It lets the wait end, then checks that the local inbox received the message for the saved address. No mail leaves the test.

```bash
env SW_TEST_MACHINE=stillwatch-g4 bash tests/target/t-settings.sh
```

```text
PASS saved five second answer deadline
[Other settings checks omitted.]
PASS local sink received the saved email
[Other settings checks omitted.]
PASS test machine is down
```
<!-- output from tests/target/t-settings-after.txt; rerun after the window -->

## Close the lab guests

Duration: 00:30

Each check stops its own guest. Run these commands for the names you used. They also work if the guests are already down.

```bash
tools/qvm down stillwatch-g1
tools/qvm down stillwatch-g2
tools/qvm down stillwatch-g3
tools/qvm down stillwatch-g4
```

The stop commands return without a message. The teardown line from the recovery check is shown below.

```text
PASS T6 test machine is down
```
<!-- output from tests/target/t6-after-stock.txt; rerun after the window -->
