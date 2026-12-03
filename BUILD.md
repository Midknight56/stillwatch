# Build Stillwatch 0.1

Use Ubuntu 24.04 in WSL. Install the licensed QNX Software Development Platform 8.0 and the QNX 8.0 Quick Start image 0.5.0 for x86_64. The host needs Bash, Make, a C11 compiler and Python 3. The guest uses the Python 3 already on the image. T0 needs no model, camera, account or internet service.

Open WSL from PowerShell in the repository folder.

```powershell
wsl.exe -d Ubuntu-24.04 -- bash -l
```

## Build and check the host contracts

```bash
source ~/qnx800/qnxsdp-env.sh
./scripts/build.sh
make -C tests/host test
```

The root Makefile builds the guard table and tests with the host C compiler in `build/host/`. It builds three guest programs and the stock launch helper with `qcc -Vgcc_ntox86_64` in `build/qnx-x86_64/`. Both build folders stay out of Git. Python parts run from source. To run only the Python checks, use `(cd tests/host/py && python3 -B -m unittest)`.

## Run the fresh guest test

Follow [Run it](README.md#run-it) to set up the guest script, run the packaged fall fixture and prepare the full release test.

The packaged fall fixture deploys six parts and records one family alert. Look for `PASS two frames, one fall, one family alert`. The full release test writes a dated table to `evidence/`. Check each row. The secure row needs a collected base policy.

## Run the same fixture without the shared machine tool

From WSL, start the judge script with the folder containing `ifs.bin` and the raw `disk-qemu`. Leave it running. Its guest has no visible window or speaker output.

```bash
bash scripts/run-qemu.sh ~/qsti/qemu/output
```

In a second WSL shell at the repository root, copy the built programs and fixture to a fresh guest. Use the Quick Start account when prompted.

```bash
ssh -p 2222 qnxuser@127.0.0.1 'umask 077 && mkdir /tmp/stillwatch'
scp -P 2222 build/qnx-x86_64/sw-{camera,guard,notify,local} \
    src/common/sw_msgs.py src/vision/sw-vision.py launcher/parts.conf \
    tests/target/t0-{guest.sh,reports.csv} qnxuser@127.0.0.1:/tmp/stillwatch/
ssh -t -p 2222 qnxuser@127.0.0.1 \
    'sudo sh -c "chmod 700 /tmp/stillwatch/sw-camera /tmp/stillwatch/sw-guard /tmp/stillwatch/sw-notify /tmp/stillwatch/sw-local && sh /tmp/stillwatch/t0-guest.sh"'
```

Close this disposable guest from its QEMU monitor with `quit`. With the serial console in front, press Ctrl+A then C to reach the monitor. The judge script opens the raw disk in snapshot mode.

## Deploy alone on the shared machine

`./scripts/deploy.sh MACHINE` installs into a fresh `/tmp/stillwatch` on an already running named guest. It refuses to overwrite an existing install. Run `tools/qvm sudo MACHINE sh /tmp/stillwatch/t0-guest.sh` to play the fixture, then `tools/qvm down MACHINE`. See [the design](DESIGN.md) for pose and voice package requirements.

## Test machines (qvm)

The tests start QNX test machines with `tools/qvm`, a script in this repo. It needs no root and no systemd: with
neither it runs QEMU in the background by itself, and it runs without KVM if KVM is missing. On Ubuntu 24.04 (or WSL)
install:

```bash
sudo apt install qemu-system-x86 qemu-utils sshpass python3-pil
```

Set `QVM_IMG` to the QNX quick start image's output folder (it holds `ifs.bin` and `disk-qemu`). The default is
`~/qsti/qemu/output`.

```bash
export QVM_IMG="$HOME/qsti/qemu/output"
tools/qvm up test-1
tools/qvm down test-1
```

## Prepare the secure test

The release test needs the base security policy for the T6 secure row. The gate collects it by itself the first time
it runs and keeps it in `build/policy/base.policy` for later runs. To collect it on its own, load the kit environment
and run this from the Stillwatch checkout. It builds an open image in `build/policy/open`, boots it once with
`tools/qvm`, saves the rules the running guest reports and stops the guest.

```bash
source ~/qnx800/qnxsdp-env.sh
bash scripts/collect-policy.sh
```

Add `--fresh` to collect it again. To use a policy you saved elsewhere, set `SW_T6_BASE_POLICY` to its path.
