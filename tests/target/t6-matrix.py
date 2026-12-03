# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Exercise supervised exits and guard decisions with seeded fall records."""
import errno
import importlib.util
import json
import os
from pathlib import Path
import random
import re
import signal
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

import sw_msgs as wire

# Worst measured vision resume: 12,458 ms with 9 active test machines (evidence/vision-timing.md).
# Twice the worst. The guard deadline checks below do not depend on this wait.
RESUME_LIMIT_S = 25


def load_probes():
    spec = importlib.util.spec_from_file_location("t6_privacy", Path(__file__).with_name("t6-privacy.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


probes = load_probes()
PARTS = ("camera", "vision", "guard", "voice", "notify", "web")
SEED = 601
ACTIVE = re.compile(r"^(sw-\S+)[ \t]+.+[ \t]ACTIVE[ \t]+INITIALIZED[ \t]+(\d+)\s*$", re.M)


def processes():
    return {name[3:]: int(pid) for name, pid in ACTIVE.findall(probes.monitor())}


def replaced(name, pid):
    new = processes().get(name, 0)
    return new if new != pid else 0


def now():
    return time.monotonic_ns() // 1_000_000


def send(record):
    fd = wire.open_device(wire.DEVICE, os.O_WRONLY)
    try:
        assert os.write(fd, record) == len(record)
    finally:
        os.close(fd)


def snapshot():
    fd = wire.open_device(wire.DEVICE, os.O_RDONLY)
    try:
        return wire.STATE_RECORD.unpack(os.read(fd, wire.STATE_RECORD.size))
    finally:
        os.close(fd)


def phase(state, pid=0):
    current = snapshot()
    return current if current[7] == state and (not pid or pid == current[5]) else None


def fall(sequence):
    stamp = now()
    record = wire.REPORT_RECORD.pack(
        wire.REPORT_RECORD.size, wire.REPORT, wire.VERSION, sequence, stamp,
        wire.LYING, 1, wire.NO_OBJECT, 100, *([wire.MISSING_POINT] * (2 * wire.POINT_COUNT)))
    send(record)
    return stamp


def answer(incident, reply):
    send(wire.ANSWER_RECORD.pack(wire.ANSWER_RECORD.size, wire.ANSWER, wire.VERSION,
                                 1, now(), incident, reply))


def receipts(port):
    with urlopen(f"http://10.0.2.2:{port}/t6/alerts", timeout=2) as response:
        return json.load(response)


def receipt(port, incident):
    try:
        return receipts(port).get(f"sw-{incident}-1", 0)
    except URLError as error:
        if getattr(error.reason, "errno", None) not in {
                errno.ECONNREFUSED, errno.ECONNRESET, errno.ETIMEDOUT}:
            raise
        return 0


def live_hang():
    old = processes()["vision"]
    os.kill(old, signal.SIGSTOP)
    try:
        time.sleep(0.4)
        assert processes()["vision"] == old, "unexpected replacement of a stopped live vision process"
        os.kill(old, 0)
    finally:
        os.kill(old, signal.SIGCONT)
    print("PASS stopped vision stayed alive and supervised")


def locked_frame():
    marker = Path("/tmp/t6-vision/locked")
    request = marker.with_name("hold-lock")
    old = processes()
    before = probes.wait_for(probes.frame, "no frame before lock test")
    request.touch()
    try:
        owner = probes.wait_for(lambda: int(marker.read_text()), "vision did not hold the frame lock")
        assert owner == old["vision"]
        os.kill(owner, signal.SIGKILL)
        probes.wait_for(lambda: replaced("camera", old["camera"]),
                        "camera was not restarted after the held lock was abandoned")
        probes.wait_for(lambda: replaced("vision", owner), "vision was not replaced")
        recovered = probes.wait_for(
            lambda: frame if (frame := probes.frame()) and frame[4] > before[4] else None,
            "camera did not publish a fresh frame after resetting the lock")
        probes.wait_for(lambda: wire.HEADER.unpack_from(snapshot()[-1])[4] >= recovered[4],
                        "vision did not report a frame after the lock reset")
    finally:
        request.unlink(missing_ok=True)
        marker.unlink(missing_ok=True)
    print("PASS killed lock holder and received a fresh vision report after pair repair")


def clear_alert():
    current = snapshot()
    if current[7] == wire.CHECKING:
        answer(current[5], wire.FINE)
    elif current[7] in {wire.ALERT_FAMILY, wire.ALERT_CONTACT}:
        answer(current[5], wire.ACK)


def shared_room():
    origin = "http://127.0.0.1:8081"

    def setup(data=None):
        request = Request(origin + "/api/setup", data=data, headers={
            "Origin": origin, "Content-Type": "application/json",
        })
        with urlopen(request, timeout=2) as response:
            return json.load(response)

    probes.wait_for(lambda: set(PARTS) <= processes().keys(), "release parts are not all active")
    saved = probes.wait_for(setup, "release setup did not open")
    saved["waits"]["answer"] = 7
    assert setup(json.dumps(saved).encode()) == {"saved": True}
    assert setup()["waits"]["answer"] == 7
    mode = Path("/tmp/t6-mode").read_text().strip()
    for role in ("guard", "notify"):
        assert probes.role(mode, role, "7102:7102", "room-read") == 0, f"{role} could not read the room"
        for action in ("room-write", "room-list", "room-create"):
            assert probes.role(mode, role, "7102:7102", action) in probes.DENIED, f"{role} could {action}"
    clear_alert()
    old = processes()
    report_time = wire.HEADER.unpack_from(snapshot()[-1])[4]
    restarted = time.monotonic()
    subprocess.run(["slmctl", "-n", probes.MONITOR, "restart sw-guard"], check=True, timeout=20)
    probes.wait_for(lambda: replaced("guard", old["guard"]), "guard did not restart after setup save")
    guard_back = time.monotonic()
    # Measure how long live vision takes to reach the new guard, so the limit comes from real runs.
    probes.wait_for(lambda: wire.HEADER.unpack_from(snapshot()[-1])[4] > report_time,
                    "vision did not resume reporting after guard restart", seconds=RESUME_LIMIT_S)
    resumed = time.monotonic()
    print(f"T6 vision resumed {round((resumed - guard_back) * 1000)} ms after the guard came back "
          f"({round((resumed - restarted) * 1000)} ms after the restart request)", flush=True)
    assert processes()["vision"] == old["vision"], "vision exited when its guard device reopened"
    # A silent camera past the quiet wait makes the guard ask on its own (UNCERTAIN, timeout, CHECKING).
    # Clear that check first, so the answer wait below comes from this test's own fall.
    clear_alert()
    probes.wait_for(lambda: snapshot()[7] not in {wire.CHECKING, wire.ALERT_FAMILY, wire.ALERT_CONTACT},
                    "guard kept an open check after the answer")
    before = snapshot()[5] or 0
    # Live vision keeps sending reports, so the snapshot time moves on. Measure from the fall record itself.
    # The guard starts the answer wait when it handles the record, a few ms after the record's stamp.
    stamp = fall(999_999)
    checked = probes.wait_for(lambda: phase(wire.CHECKING), "fall did not start a check")
    assert checked[5] != before, "the check did not come from this test's fall"
    wait = checked[6] - stamp
    assert 7000 <= wait <= 7500, f"release guard used {wait} ms after the setup page saved 7000 ms"
    clear_alert()
    print("PASS release guard used the seven second answer wait saved through web setup")


def trial(port, part, index, sequence, randomizer, last):
    clear_alert()
    fall(sequence)
    checked = probes.wait_for(lambda: phase(wire.CHECKING), "fall did not start a check")
    incident = checked[5]
    assert incident > last, "incident identity was reused"
    late = index > 0 and index % 5 == 0
    if late:
        answer(incident, wire.HELP)
        original = probes.wait_for(lambda: phase(wire.ALERT_FAMILY, incident), "no family state")
        probes.wait_for(lambda: receipt(port, incident), "missing family receipt before late kill")
    else:
        original = checked

    time.sleep(randomizer.uniform(0.01, 0.15))
    old = processes()[part]
    os.kill(old, signal.SIGKILL)
    probes.wait_for(lambda: replaced(part, old), f"{part} did not restart")
    current = probes.wait_for(lambda: phase(original[7], incident), f"{part} lost incident phase")
    assert current[5:8] == original[5:8], f"{part} changed the incident or deadline"

    if not late and index:
        answer(incident, wire.HELP)
    family = probes.wait_for(lambda: phase(wire.ALERT_FAMILY, incident),
                             f"{part} lost the family alert", seconds=18)
    if index == 0:
        assert family[4] >= checked[6], "family alert preceded the answer deadline"
    count = 2 if late and part == "notify" else 1
    probes.wait_for(lambda: receipt(port, incident) >= count, f"{part} lost the family receipt")
    answer(incident, wire.ACK)
    assert snapshot()[5] == 0, "matching acknowledgement did not clear the incident"
    return incident


def run(port, repetitions):
    selected = tuple(part for part in PARTS if part != "web" or Path("sw-web").is_file())
    probes.wait_for(lambda: set(selected) <= processes().keys(), "release parts are not all active")
    live_hang()
    locked_frame()
    last = snapshot()[5]
    randomizer = random.Random(SEED)
    sequence = 1_000_000
    dedicated = set()
    for part in selected:
        for index in range(repetitions):
            sequence += 1
            last = trial(port, part, index, sequence, randomizer, last)
            dedicated.add(f"sw-{last}-1")
            print(f"TRIAL {part} {index + 1} incident {last} family 1")
        print(f"PASS {part} restarts {repetitions} of {repetitions}")
    observed = receipts(port)
    assert dedicated <= observed.keys(), "one or more trial alerts are missing"
    print(f"PASS {len(dedicated)} distinct incidents, family alerts and preserved deadlines")
    if len(selected) != len(PARTS):
        print("SKIP web was absent from the build")


if __name__ == "__main__":
    if Path("sw-web").is_file():
        shared_room()
    if int(sys.argv[2]):
        run(int(sys.argv[1]), int(sys.argv[2]))
