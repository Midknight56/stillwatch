import os
from pathlib import Path
import random
import signal
import statistics
import subprocess
import sys
import time


LOG = Path("/tmp/e1c6/heartbeat.log")
CONTROL = "/dev/slm-e1c6"
COMPONENT = "e1c6probe"


def read_ticks():
    if not LOG.exists():
        return []
    lines = LOG.read_text().split("\n")[:-1]
    return [tuple(map(int, line.split())) for line in lines]


def next_start(old_pid, started_at=0):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        for pid, stamp in read_ticks():
            if pid != old_pid and (old_pid is None or stamp >= started_at):
                return pid, stamp
        time.sleep(0.02)
    raise RuntimeError(f"no heartbeat from a new process after pid={old_pid}")


def check_hang(pid):
    os.kill(pid, signal.SIGSTOP)
    try:
        time.sleep(0.2)
        stopped = read_ticks()
        time.sleep(5)
        os.kill(pid, 0)
        if read_ticks() != stopped:
            raise RuntimeError("heartbeat changed while the process was stopped")
        active = subprocess.check_output(
            ["slmctl", "-n", CONTROL, f"active -p {pid}"], text=True
        )
        if COMPONENT not in active:
            raise RuntimeError(f"stopped process missing from active list: {active!r}")
        print(f"HANG same_pid={pid} new_ticks=0 observation_s=5 active=yes")
    finally:
        os.kill(pid, signal.SIGCONT)

    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        ticks = read_ticks()
        if len(ticks) > len(stopped) and ticks[-1][0] == pid:
            print(f"RESUME same_pid={pid} heartbeat=yes")
            return
        time.sleep(0.02)
    raise RuntimeError("heartbeat did not resume in the same process")


def main():
    rng = random.Random(6420)
    gaps = []
    pid, _ = next_start(None)
    print(f"START pid={pid}")
    for trial in range(1, 21):
        pause = rng.uniform(0.25, 1.75)
        time.sleep(pause)
        old_pid = pid
        started_at = time.monotonic_ns()
        os.kill(old_pid, signal.SIGKILL)
        pid, stamp = next_start(old_pid, started_at)
        gap_ms = (stamp - started_at) / 1_000_000
        gaps.append(gap_ms)
        print(f"KILL {trial:02d} pause_s={pause:.3f} old_pid={old_pid} "
              f"new_pid={pid} gap_ms={gap_ms:.3f}")
    check_hang(pid)
    print(f"PASS restarts={len(gaps)}/20 gap_ms_min={min(gaps):.3f} "
          f"gap_ms_median={statistics.median(gaps):.3f} gap_ms_max={max(gaps):.3f}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        sys.exit(1)
