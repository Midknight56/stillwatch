# Stillwatch

A home fall check and family alert for QNX 8.0 ([versions](evidence/sources.md)).

Watch the film: [69 seconds of a live run](evidence/film/stillwatch.mp4), with the [scene guide](film/README.md), [spoken lines](evidence/film/narration.srt) and [six stills](evidence/film/).

## Judging criteria at a glance

**Technological Implementation.** A small guard process keeps its own countdown. If vision stops or crashes after a check starts, the guard can still send the family alert. T6 kept the deadlines and sent the alerts through 600 of 600 forced restarts on the stock image and 600 of 600 on the secure image. The secure image run feeds a fixed pose result, so every restart lands in the same check and the countdown is the only thing under test. [Check it](evidence/gate-20261203-163441.md)

**Design.** The family phone page shows the alert and lets a family member mark it OK. A local setup page saves the contacts, room zones, quiet hours and waits. T5 saw 1 email in the local sink when no answer came. [Check it](evidence/gate-20261203-163441.md)

**Potential Impact.** An older person can have a fall while their family is away. WHO estimates about 842,000 deaths from falls worldwide in 2023, and about 71% of them were adults aged 60 or older ([WHO fact sheet](https://www.who.int/news-room/fact-sheets/detail/falls), [quote](evidence/sources.md)). Stillwatch asks if they are OK, then alerts their family if they ask for help or give no answer. In a study of people over 90, 30% (20 of 66) of those who fell lay on the floor for an hour or more, and lying that long was strongly associated with serious injuries and hospital admission ([BMJ study](https://www.bmj.com/content/337/bmj.a2227), [quote](evidence/sources.md)). Stillwatch does not wait for the person to press a call button: in T9, on a QEMU test machine, its family alert reached the local relay 100 of 100 times within 5,750 ms of the fall, 5,048.5 ms at the median ([T9 lines](evidence/t9-gate-20261203-1634.txt)). It detected 6 of 6 scripted falls with 0 false alarms in T3. [Check it](src/vision/tests/t3-d3-try-2.txt)

**Innovation & AI Creativity.** Vision uses body pose and room zones to tell a fall from a rest on a bed or sofa. The AI reports what it sees and the guard decides when to alert. In the newest full release test on QEMU test machines, with vision processing frames, the guard's countdown error was 1 ms at the 99th percentile and 22 ms at worst across 1,000 falls, with 3 active test guests at the start and 4 at the end. [Check it](evidence/t8-gate-20261203-1634.txt)

## In short

Stillwatch helps an older person living alone and their family. A fall can leave the person unable to reach their phone. On QNX 8.0, Stillwatch looks for a fall, asks if the person is OK and can send a family alert. It sent all 600 alerts in the stock image restart test ([T6 stock](tests/target/t6-after-stock.txt), [versions](evidence/sources.md)). The question the person hears is a recorded voice, made with a speech service, and played on the QNX guest.

## Why QNX 8.0

The guard is the one part that must never miss its deadline, so it runs as its own small process. Vision can stop or
restart, and the guard does not wait for it.

- The answer countdown is a QNX timer that sends a pulse to the guard's own channel when the wait ends ([guard.c](src/guard/qnx/guard.c#L444)).
- The guard serves alerts and replies as paths through a resource manager, so the other parts use plain open, read and write ([guard.c](src/guard/qnx/guard.c#L457)).
- The launch monitor restarts a part that stops ([start.sh](launcher/start.sh)). The secure image gives each part only the rights it needs ([build-image.sh](policy/build-image.sh)).

The result: T6 forced 600 restarts on each image and every alert went out with its deadline kept ([stock](tests/target/t6-after-stock.txt), [secure](tests/target/t6-after-typed.txt)). With vision busy, the guard's countdown error was 22 ms or less over 1,000 falls in the newest full release test on QEMU test machines ([T8](evidence/t8-gate-20261203-1634.txt)).

With vision stopped and busy work on the guard's CPU, T9 measured the time from a scripted fall to the local family relay on one QNX guest in a QEMU test machine. In the newest full release test, at low priority the median was 6,322 ms and 0 of 100 alerts reached the relay within 5,750 ms. At release priority the median was 5,048.5 ms and 100 of 100 alerts reached it within the same limit ([T9 lines](evidence/t9-gate-20261203-1634.txt)).

## Try the demo

The demo shows one fall from start to finish on the family page: a check, the family alert, then the emergency contact alert unless someone taps OK.

From this folder in Ubuntu, with a C compiler, Make and Python installed, run:

```bash
make demo
```

Open the printed family page address when it appears. Watch the camera picture and pose go from standing to lying as the check starts. Tap **I'm OK** during the check, or wait for the family alert and then the emergency contact alert. Press Ctrl+C to stop. Run the command again for a fresh check.

The host demo uses the portable guard and the real family page with saved pose reports and camera pictures from a real fall video. It needs no guest, webcam, sound or external mail service.

## Run it

Use Ubuntu 24.04 in WSL on Windows. Install the QNX Software Development Platform 8.0 at `~/qnx800` and the QNX 8.0 Quick Start image for QEMU on x86_64. Install Git and Node.js on Windows. The relay test uses Node.js 22.12.0 or newer and its bundled npm. The render script needs Blender 5.2 on Windows. See [BUILD.md](BUILD.md) for paths and setup, and [versions](evidence/sources.md).

In WSL, set `repository` to the Git URL of this repository. Clone under a Windows drive so the Windows render and relay commands can read the files.

```bash
git clone --branch main --single-branch "$repository" stillwatch
cd stillwatch
sudo apt install -y build-essential curl unzip ffmpeg openssh-client python3-venv qemu-system-x86 qemu-utils sshpass python3-pil espeak-ng sox
node.exe --version
export QVM_IMG="$HOME/qsti/qemu/output"
source "$HOME/qnx800/qnxsdp-env.sh"
./scripts/build.sh
make -C tests/host test
```

Set `QVM_IMG` to your Quick Start output folder if it differs from the example. It must hold `ifs.bin` and `disk-qemu`. The included `tools/qvm` starts a guest without a window or speaker output. Try the packaged fixture, which plays a scripted fall and records a family alert on the guest.

```bash
(
    set -e
    machine=stillwatch-demo
    trap 'tools/qvm down "$machine" >/dev/null' EXIT
    tools/qvm up "$machine" >/dev/null
    ./scripts/deploy.sh "$machine"
    tools/qvm sudo "$machine" sh /tmp/stillwatch/t0-guest.sh
)
```

Build the test clips and two empty room pictures. Set `STILLWATCH_BLENDER` to the WSL path to Blender if you installed it elsewhere.

```bash
sim/render_all.sh
python3 sim/test_labels.py
blender=${STILLWATCH_BLENDER:-/mnt/c/Program Files/Blender Foundation/Blender 5.2/blender.exe}
mkdir -p clips/out/empty
"$blender" -b -t 4 --factory-startup --python-exit-code 1 \
    --python "$(wslpath -m "$PWD/evidence/first-checks/E1-C5b/render.py")" -- \
    --output "$(wslpath -m "$PWD/clips/out/empty")" \
    --assets "$(wslpath -m "$PWD/sim/assets")" --empty
```

Set up the T7 phone test. It runs a browser without a window.

```bash
python3 -m venv "$PWD/build/t7"
export SW_TEST_PYTHON="$PWD/build/t7/bin/python"
"$SW_TEST_PYTHON" -m pip install playwright==1.61.0
export PLAYWRIGHT_BROWSERS_PATH="$HOME/.cache/ms-playwright"
"$SW_TEST_PYTHON" -m playwright install --with-deps --only-shell chromium
export SW_TEST_CHROME="$PLAYWRIGHT_BROWSERS_PATH/chromium_headless_shell-1228/chrome-headless-shell-linux64/chrome-headless-shell"
test -x "$SW_TEST_CHROME"
```

The T4 voice test also needs the companion [sound driver source](https://github.com/Midknight56/qnx-virtio-snd). That repository is private until the entry is published. Set `sound_repository` to its Git URL or to a local copy. Windows needs the Microsoft David Desktop and Microsoft Zira Desktop voices. These steps build the driver in a temporary folder. The test records all sound to a file.

```bash
sound_work=$(mktemp -d)
export SW_VOICE_SOUND_DIR="$sound_work/files"
git clone "$sound_repository" "$sound_work/source"
git -C "$sound_work/source" checkout --detach a42d7f78a230a43fbe0ce6e9efcf587e7c9cf096
bash "$sound_work/source/scripts/build.sh"
mkdir -p "$SW_VOICE_SOUND_DIR/x86_64"
cp "$sound_work/source/build/x86_64/sndrv-ctrl-virtio_snd.so" "$SW_VOICE_SOUND_DIR/x86_64/"
cp "$sound_work/source/conf/io_snd_virtio.conf" "$SW_VOICE_SOUND_DIR/"
```

The full release test includes T6 on the secure image. The gate collects the base policy for that row by itself into `build/policy/` ([Prepare the secure test](BUILD.md#prepare-the-secure-test)). The guest needs access to its package feed for `python3-mediapipe-cpu` and `whisper.cpp`. T5 starts a local email sink and a local relay. It sends no real email. The test writes its results to `evidence/`. Read every row, including the secure row.

```bash
./scripts/gate.sh
```

## Check it

| Claim | Where to look |
| --- | --- |
| T6 sent 600 of 600 family alerts and kept the deadlines on each image | [Stock test](tests/target/t6-after-stock.txt), [secure test](tests/target/t6-after-typed.txt), [quiet run after the check fix](evidence/t6-quiet-slot.md) |
| T5 sent 1 email to the local sink | [Release test](evidence/gate-20261203-163441.md), T5 row |
| T3 detected 6 of 6 falls with 0 false alarms | [Vision scores](src/vision/tests/t3-d3-try-2.txt) |
| T8 checked 1,000 falls under vision load in the newest full release test on QEMU test machines. Stillwatch countdown error was 1 ms at the median, 1 ms at the 99th percentile and 22 ms at the highest. There were 3 active test guests at the start and 4 at the end. | [T8 lines](evidence/t8-gate-20261203-1634.txt), [release test](evidence/gate-20261203-163441.md) |
| T9 used a 5,000 ms answer window and a 750 ms receipt margin. In the newest full release test on a QEMU test machine the 99th percentile was 6,705 ms at low priority and 5,094 ms at release priority. | [T9 lines](evidence/t9-gate-20261203-1634.txt), [release test](evidence/gate-20261203-163441.md), first paired run data: [release half](tests/target/t9-priority-after.csv), [low half](tests/target/t9-priority-before.csv) |
| Vision rules used 40 tuning clips. T3 scored 20 held out clips. | [Clip checks](evidence/tune-clips.md) |
| T3 scored evening cup use at 21 of 33, all cup use at 53 of 66, and standing at 1,131 of 1,324 | [Vision scores](src/vision/tests/t3-d3-try-2.txt) |


## Honest limits

In the simulator, T3 scored evening cup use at 21 of 33 frames. All cup use scored 53 of 66. Standing scored 1,131 of 1,324. We used 40 tuning clips and scored 20 held out clips from the same simulator. [T3 scores](src/vision/tests/t3-d3-try-2.txt)

Real clips are much harder than the simulator. On 160 public clips ([GMDCSA24](https://github.com/ekramalam/GMDCSA24-A-Dataset-for-Human-Fall-Detection-in-Videos), MIT licence) we tuned vision on two people and kept two people held out. On the held out clips, vision found 1 of 38 falls before tuning and 17 of 38 after, with 1 false alarm in 42 daily activity clips. Posture was right on 5,101 of 6,048 labelled frames, up from 1,636. It still misses more than half of real falls, most of all in dim light ([held out scores](src/vision/tests/real-heldout.md), [tuning](src/vision/tests/real-tuning.md)). The vision part is replaceable; the guard, delivery and recovery claims do not depend on it.

The simulated sofa case scored `unknown=120/120`. The sofa hides both hips and the legs, which the standing check needs. We plan to test whether visible upper body points across several frames can recover the standing pose without adding false alarms. [T3 scores](src/vision/tests/t3-d3-try-2.txt), [sofa labels](clips/sofa_occlusion.labels.json)

The phone tests use a local email sink and no paid SMS. T6 uses a fixed pose result on the secure image. The T8 countdown check runs in QEMU test machines on a shared test PC. The headline uses the 1,000 falls that met the vision load target. Counting all 1,010 observed falls of that run, the highest countdown error was also 22 ms ([T8 lines](evidence/t8-gate-20261203-1634.txt)). The previous full release test had 16 ms at worst over its 1,000 target falls, with 11 active test guests at the start and 7 at the end ([previous T8](evidence/t8-gate-20261203-0702.txt)). The one before it had 6 ms at worst ([older T8](evidence/history/t8-gate-20261203.txt)). An earlier T8 run with 2 active guests at the start and 5 at the end had 3 ms at worst over its 1,000 target falls and 19 ms over all 1,011 observed falls ([earlier T8](tests/target/t8-after.txt), [data](tests/target/t8-after.csv)).

The first fresh clone check found a fault in the T6 setup check itself: it measured the saved wait from a time that moves on with every vision report. After the fix, T6 passed 600 of 600 on the stock image and 600 of 600 on the secure image, with no other test machines running. [Quiet run](evidence/t6-quiet-slot.md), [fresh clone results](evidence/1-z1-fresh-clone.md)

Live vision is slow to come back in QEMU test machines on a busy PC. After a guard restart it took 5,663 to 12,458 ms to report again, with 9 active test machines. Under T8 load it took up to 657 ms to see a new fall, with 8 active. This is the model on a loaded test PC, not the guard. In a separate release run the same night, the guard's countdown error stayed at 18 ms or less against a 100 ms limit. The test waits for vision are set from these numbers ([vision timing](evidence/vision-timing.md)).

## Licence

[Apache 2.0](LICENSE)

## Credits

[MediaPipe pose model card](https://storage.googleapis.com/mediapipe-assets/Model%20Card%20BlazePose%20GHUM%203D.pdf)

[MakeHuman body and rig](https://github.com/makehumancommunity/mpfb2/tree/d9648f3257a0b9712281d466245f30d656250154/src/mpfb/data)

[MakeHuman system assets](https://static.makehumancommunity.org/assets/assetpacks/makehuman_system_assets.html)

[Speech model card](https://huggingface.co/ggerganov/whisper.cpp)

[Playwright](https://playwright.dev/python/docs/browsers)
