# Stillwatch family view

The family page shows the latest guard state, pose, the newest camera picture, health, day timeline and alert history. The OK button is active while the guard is checking. It sends FINE with the incident shown on the page.

Home setup runs on a second local address. Use the grid to trace the floor, bed, sofa or chair. You can tap the corners or enter coordinates as percentages. Setup saves those zones in the room file read by vision. Give vision the same room file when it starts. The file must already contain a private room reference for live vision. Setup keeps that reference and the other calibration values. The browser receives only zone coordinates and setup fields.

## Guest launch

Place the Python files, HTML, CSS and JavaScript in this folder next to the shared `sw_msgs.py` on the guest. Start the web service after the guard. Give it read access to both guard devices and the guard log, write access to the answer device, and a private writable directory for its history and room setup. Pass the guard working directory to `--data-dir` and the vision room file to `--room` if they are in separate locations.

```sh
python3 -B sw-web.py --data-dir /tmp/stillwatch --room /tmp/stillwatch/room.json
```

Both ports listen at `127.0.0.1` on the guest. The family view is on port 8080 and setup is on port 8081. For a local demo, forward the ports over SSH. For separate family devices, use an authenticated HTTPS proxy (a service that checks who can connect) for port 8080. Set `--family-origin` to its exact HTTPS address and pass its original Host header through. Keep port 8081 on the guest loopback or in a private admin tunnel.

The day timeline records observed changes for up to seven days, within a limit of 4,096 entries. It uses the home's calendar. Earlier alerts from the guard log still show up in alert history. Their dates are shown only when the web service observed the matching alert. The guard log does not store dates.

Contact names, emergency email, quiet hours and waits are stored under `stillwatch_web` in the room file. The guard reads the waits when it starts (5 to 600 seconds, else the defaults). Notify uses the saved email as the emergency contact and falls back to `/etc/stillwatch/contacts.conf`. Quiet hours only make the voice question softer; they never stop a question or an alert.

## Test

Run from the repo root in Ubuntu 24.04 under WSL. Set `SW_TEST_PYTHON` to a Python executable with Playwright installed (the lead uses `python3 -m venv ~/.venvs/sw-t7 && ~/.venvs/sw-t7/bin/pip install playwright==1.61.0`, then `SW_TEST_PYTHON=~/.venvs/sw-t7/bin/python`). Set `SW_TEST_CHROME` if the hidden Chromium executable is outside the QNX browser cache. The test uses a temporary guest and a private connection. It tears down the guest after the run.

```sh
source ~/qnx800/qnxsdp-env.sh
bash tests/target/t7-web.sh
```
