# Stillwatch fresh clone check

2 December 2026. The commands ran in Ubuntu 24.04 under WSL. The clone was on a Windows drive at main commit `c92b84f`. The QNX kit, Quick Start image, and Windows programs were already installed.

## Documentation check

A temporary check tested the criteria order, numbered proof, local links, run steps and stated limits. It ran before the edits and again after them. [Before](1-z1-before.txt), [after](1-z1-after.txt)

## Commands and results

| Command | Result |
| --- | --- |
| `git clone --branch main --single-branch /mnt/d/Projects/qnx-entries/stillwatch build/z1-fresh` | Fresh clone created. |
| `cd build/z1-fresh` and `git rev-parse --short HEAD` | Read `c92b84f`. |
| `sudo apt install -y build-essential curl unzip ffmpeg openssh-client python3-venv qemu-system-x86 qemu-utils sshpass python3-pil espeak-ng sox` | Exit 0. |
| `node.exe --version` | Read `v24.19.0`. |
| `chmod +x tools/qvm` | Exit 0. The file has mode `100644` in Git. |
| `export QVM_IMG="$HOME/qsti/qemu/output"` and `source "$HOME/qnx800/qnxsdp-env.sh"` | Selected the Quick Start image and the kit. |
| `./scripts/build.sh` and `make -C tests/host test` | Build passed. Host tests passed. |
| `tools/qvm up "$machine"` and `./scripts/deploy.sh "$machine"` | Started a disposable guest and installed six parts plus the fixture. |
| `tools/qvm sudo "$machine" sh /tmp/stillwatch/t0-guest.sh` | `PASS two frames, one fall, one family alert`. |
| `tools/qvm down "$machine"` | Fixture guest down. |
| `sim/render_all.sh` and `python3 sim/test_labels.py` | Wrote 20 clips and passed 2 label tests. |
| `blender=${STILLWATCH_BLENDER:-/mnt/c/Program Files/Blender Foundation/Blender 5.2/blender.exe}` and `mkdir -p clips/out/empty` | Ready to render the empty room. |
| Empty room render command below | Wrote the day and evening pictures. |
| `python3 -m venv "$PWD/build/t7"` and `export SW_TEST_PYTHON="$PWD/build/t7/bin/python"` | Created and selected the test environment. |
| `"$SW_TEST_PYTHON" -m pip install playwright==1.61.0` | Exit 0. |
| `export PLAYWRIGHT_BROWSERS_PATH="$HOME/.cache/ms-playwright"` and `"$SW_TEST_PYTHON" -m playwright install --with-deps --only-shell chromium` | Installed the browser and required libraries. |
| `export SW_TEST_CHROME="$PLAYWRIGHT_BROWSERS_PATH/chromium_headless_shell-1228/chrome-headless-shell-linux64/chrome-headless-shell"` and `test -x "$SW_TEST_CHROME"` | Selected the browser that matches the pinned test package. |
| `bash tests/target/t7-web.sh` with an assigned `SW_TEST_MACHINE` | Passed all phone and setup checks. The guest is down. |
| `git.exe archive HEAD relay \| tar -t` | Listed 35 relay paths from the WSL clone on the Windows drive. |
| `python3 tests/target/t8-receipt.py tests/target/t8-after.csv 2 5` | The stored 1,000 fall result checked out, with 2 active guests at the start and 5 at the end. |

```bash
"$blender" -b -t 4 --factory-startup --python-exit-code 1 \
    --python "$(wslpath -m "$PWD/evidence/first-checks/E1-C5b/render.py")" -- \
    --output "$(wslpath -m "$PWD/clips/out/empty")" \
    --assets "$(wslpath -m "$PWD/sim/assets")" --empty
```

## Voice driver setup

The full check uses a sound driver from a separate project. Its source was private at the time of the check. I used a local clone as the source and built the checked revision in a temporary WSL folder.

| Command | Result |
| --- | --- |
| `sound_work=$(mktemp -d)` and `export SW_VOICE_SOUND_DIR="$sound_work/files"` | Selected a temporary work folder. |
| `git clone "$sound_repository" "$sound_work/source"` | Cloned the companion source. |
| `git -C "$sound_work/source" checkout --detach 63d02899a58d75f4d294270679af75927dc62993` | Selected the same driver revision as the shared test bundle. |
| `bash "$sound_work/source/scripts/build.sh"` | Built the driver. |
| `mkdir -p "$SW_VOICE_SOUND_DIR/x86_64"` | Created the folder for the voice test. |
| `cp "$sound_work/source/build/x86_64/sndrv-ctrl-virtio_snd.so" "$SW_VOICE_SOUND_DIR/x86_64/"` and `cp "$sound_work/source/conf/io_snd_virtio.conf" "$SW_VOICE_SOUND_DIR/"` | Staged the two test files outside the checkout. |
| `bash tests/target/t4-voice.sh` with an assigned `SW_TEST_MACHINE` | Heard each of the four recorded questions exactly once. The guest is down. |

## Secure image setup

I ran the commands in [Prepare the secure test](../BUILD.md#prepare-the-secure-test) with an assigned test machine name. The open image was made in an empty subfolder. The base rule text was read through SSH with the disposable key, and the guest was taken down.

| Command | Result |
| --- | --- |
| `policy_work=$(mktemp -d)`, `ssh-keygen -q -t ed25519 -N '' -f "$policy_work/guest-key"` and `mkdir "$policy_work/open"` | Created an empty build folder and a disposable key. |
| `mkqnximage --noprompt --type=qemu --boot-mode=qemu --graphics=no --python=yes --slm=yes --secpol=open --ssh-ident="$policy_work/guest-key.pub"` from the open folder | Created the open image. |
| `QVM_IMG="$policy_work/open/output" tools/qvm up "$machine"` and `tools/qvm info "$machine"` | Started the guest and read its forwarded port. |
| The SSH command in [BUILD.md](../BUILD.md#prepare-the-secure-test), then `test -s "$policy_work/base.policy"` and `tools/qvm down "$machine"` | Wrote the base rules. The guest was taken down. |
| `export SW_T6_BASE_POLICY="$policy_work/base.policy"` and `bash policy/build-image.sh "$SW_T6_BASE_POLICY" "$policy_work/secure" "$policy_work/guest-key.pub"` | Built a secure image with the collected rules. |
| `bash tests/target/t6-recovery.sh` with `SW_T6_MODE=typed`, `SW_T6_POSE=fixture`, `SW_T6_TRIALS=1`, the secure image, and its key | Checked the active policy, 6 restarts and 6 family alerts. The guest is down. |

## Release test

I ran `./scripts/gate.sh` with an assigned machine prefix and a base policy already collected from the same kit. This run used a browser that was already installed. The phone test also passed on its own with the exact browser listed in the README.

The stock T6 row exited 1 at `tests/target/t6-matrix.py:171` with `AssertionError: release guard used 4459 ms after the setup page saved 7000 ms`. A repeat of `bash tests/target/t6-recovery.sh` with `SW_T6_MODE=stock`, `SW_T6_POSE=live` and `SW_T6_TRIALS=100` exited 1 at that line with `6230 ms`. Both stock guests are down.

The test subtracts the snapshot time from the deadline. The guard can publish a newer snapshot time when it accepts a vision report during an open check. The same deadline then gives a smaller difference. These two runs did not reach the stock restart count. The README links the earlier release run for the 600 stock alerts.

| Row | Result |
| --- | --- |
| Host, T0, T1, T2 and T3 | Passed. |
| T4 | Passed. The four questions were recorded and heard once each. |
| T5 | Passed. One email reached the local sink. Both request caps held. |
| T6 stock | Exit 1 at the setup assertion. |
| T6 secure | Passed. The boot policy was active. All 600 incidents kept their deadlines and sent their family alerts. |
| T7 and Settings | Passed. |
| T8 | Stopped with status 130 ahead of the shared quiet window. The fresh countdown run is incomplete. |

The script exited 1 and reported 2 failed of 12 rows, counting the stop as a failure. No new countdown figure is reported here. The final machine list showed 0 active guests out of the 19 names used by these checks.

Update, 3 Dec 2026: this record used driver revision 63d02899. The README now pins driver revision a42d7f78a230a43fbe0ce6e9efcf587e7c9cf096 for every voice test, and T4 passed on it ([T4 on a42d7f78](t4-driver-a42d7f78.txt)).

## Second fresh clone, 3 Dec 2026

I cloned main again at commit `1205eb4` into an empty folder. I ran every step in the README in order, then the full release test. Every step exited 0.

| Command | Result |
| --- | --- |
| `git clone --branch main --single-branch /mnt/d/Projects/qnx-entries/stillwatch stillwatch-fresh` | Read `1205eb4`. |
| `node.exe --version` | Read `v24.19.0`. `tools/qvm` has mode `100755` in Git. |
| `./scripts/build.sh` and `make -C tests/host test` | Exit 0. |
| `sim/render_all.sh`, `python3 sim/test_labels.py` and the empty room render | Exit 0. |
| `python3 -m venv build/t7`, `pip install playwright==1.61.0` and `playwright install --with-deps --only-shell chromium` | Exit 0. The pinned browser file exists. |
| Clone the sound driver, `git checkout a42d7f78a230a43fbe0ce6e9efcf587e7c9cf096`, `scripts/build.sh`, copy the two driver files | Exit 0. |
| `./scripts/gate.sh` | Exit 0. 0 failed of 13 rows ([release test](gate-20261203-163441.md)). |

T8 checked 1,000 falls under vision load. The countdown error was 1 ms at the median, 1 ms at the 99th percentile and 22 ms at the highest, with 3 active test guests at the start and 4 at the end ([T8 lines](t8-gate-20261203-1634.txt)). In T9, 100 of 100 release priority alerts reached the local relay within 5,750 ms, and 0 of 100 low priority alerts did ([T9 lines](t9-gate-20261203-1634.txt)).
