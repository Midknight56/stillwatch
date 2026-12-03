# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Save the real shell output and its arrival times."""

import codecs
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import time


PROMPT = "QNX# "


class Session:
    def __init__(self, process, raw):
        self.process = process
        self.raw = raw
        self.decode = codecs.getincrementaldecoder("utf-8")()
        self.events = []
        self.start = None

    def at_prompt(self, limit):
        deadline = time.monotonic() + limit
        output = ""
        while time.monotonic() < deadline:
            ready, _, _ = select.select([self.process.stdout], [], [], deadline - time.monotonic())
            if not ready:
                break
            data = os.read(self.process.stdout.fileno(), 4096)
            if not data:
                break
            self.raw.write(data)
            chunk = self.decode.decode(data)
            if self.start is not None and chunk:
                self.events.append([time.monotonic() - self.start, chunk])
            output += chunk
            if output.endswith(PROMPT):
                return output
            if len(output) > 65_536:
                raise ValueError("The guest shell produced too much output")
        raise ValueError("The guest shell did not return to its prompt")

    def send(self, command):
        self.process.stdin.write((command + "\n").encode())
        self.process.stdin.flush()

    def capture(self):
        initial = self.at_prompt(20)
        if initial.splitlines()[-1] != PROMPT:
            raise ValueError("The guest prompt was not on its own line")
        self.start = time.monotonic()
        self.events.append([0, initial])
        self.send("uname -a")
        self.at_prompt(5)
        self.send("sh /tmp/stillwatch-film/demo.sh")
        self.at_prompt(29)
        self.send("exit")
        if self.process.wait(timeout=5):
            raise ValueError("The guest demo did not finish")
        return self.events


def record(port, output):
    command = [
        "sshpass", "-p", "qnxuser", "ssh", "-tt", "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=8",
        "-p", port, "qnxuser@127.0.0.1", "env ENV=/dev/null TERM=dumb PS1='QNX# ' sh -i",
    ]
    with (output / "terminal.raw").open("wb") as raw, (output / "connection.log").open("wb") as log:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as remote:
            try:
                events = Session(remote, raw).capture()
            finally:
                if remote.poll() is None:
                    remote.kill()
                    remote.wait()
    (output / "terminal.json").write_text(json.dumps(events) + "\n", encoding="utf-8")


if __name__ == "__main__":
    try:
        record(sys.argv[1], Path(sys.argv[2]))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
