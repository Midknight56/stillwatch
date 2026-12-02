# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
import csv
import os
import shutil
import subprocess
import time
from pathlib import Path

import sw_msgs as wire

GUARD = Path(wire.DEVICE)
SPEECH = Path("/dev/speech/alert")
QUESTIONS = ["Are you okay or do you need help?", "Can you tell me if you are fine or need help?",
             "Do you feel fine or do you need help?", "Are you all right or do you need help?"]
REPLIES = {"FINE": wire.FINE, "HELP": wire.HELP, "NONE": wire.NONE}


def wait_until(test, message):
    stop = time.monotonic() + 16
    while time.monotonic() < stop:
        value = test()
        if value:
            return value
        time.sleep(0.05)
    raise AssertionError(message)


def publish(incident=0):
    now = time.monotonic_ns() // 1_000_000
    state = wire.CHECKING if incident else wire.NORMAL
    deadline = now + 15000 if incident else 0
    snapshot = wire.STATE_RECORD.pack(wire.STATE_RECORD.size, wire.STATE, wire.VERSION, 1, now,
                                      incident, deadline, state, bytes(wire.REPORT_RECORD.size))
    Path("next-snapshot").write_bytes(snapshot)
    os.replace("next-snapshot", "snapshot")
    return now, deadline


def answers():
    path = Path("answers")
    return path.read_bytes() if path.exists() else b""


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main():
    assert not GUARD.exists() and not SPEECH.exists(), "T4 needs unused device paths"
    with open("sentences.csv", newline="") as manifest:
        clips = list(csv.DictReader(manifest))
    processes = []
    reply_dir = Path("voice-replies")
    reply_dir.mkdir(mode=0o700)

    def start(*argv):
        process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=output, stderr=output)
        processes.append(process)
        return process

    def start_voice(mode="auto"):
        return start("./sw-voice", "--speech", mode)

    with open("voice.log", "w") as output:
        try:
            publish()
            start("./device", str(GUARD))
            wait_until(GUARD.exists, "The guard test device did not appear")
            voice = start_voice()
            size = wire.ANSWER_RECORD.size
            total_correct = 0
            controls = 0
            for offset, clip in enumerate(clips):
                incident = 101 + offset
                if offset == 3:
                    start("./device", str(SPEECH))
                    wait_until(SPEECH.exists, "The speech test device did not appear")
                    stop(voice)
                    voice = start_voice("files")
                elif offset == 4:
                    stop(voice)
                    voice = start_voice()

                opened, deadline = publish(incident)
                if offset == 0:
                    wait_until(lambda: Path("voice-progress").exists(), "Voice did not see CHECKING")
                    assert not answers(), "Voice answered before the file was available"
                staged = reply_dir / "incoming.wav"
                original = Path("clips") / f"{clip['id']}.wav"
                shutil.copyfile(original, staged)
                staged.replace(reply_dir / f"{incident}.wav")
                goal = (offset + 1) * size
                records = wait_until(lambda: answers() if len(answers()) >= goal else None,
                                     f"No reply record for {clip['id']}")
                assert len(records) == goal, "Unexpected extra answer record"
                raw = records[-size:]
                length, kind, version, count, when, linked, reply = wire.ANSWER_RECORD.unpack(raw)
                assert (length, kind, version, linked) == (size, wire.ANSWER, wire.VERSION, incident)
                assert count and opened <= when < deadline and raw[-7:] == bytes(7)
                if clip["expected"] == "NONE":
                    assert reply == wire.NONE, f"Noise or silence became an answer: {clip['id']}"
                    controls += 1
                else:
                    total_correct += reply == REPLIES[clip["expected"]]
                time.sleep(0.25)
                assert len(answers()) == goal, "Voice replied twice to the same incident"
                if offset == 0:
                    stop(voice)
                    voice = start_voice()
                    time.sleep(0.4)
                    assert len(answers()) == goal, "Restart repeated the answer"
                if offset < 4:
                    assert not Path("sentences").exists(), "Fallback sent a device question"
                if offset == 0:
                    print("PASS repeated CHECKING yielded one question and one linked reply record", flush=True)

            publish()
            assert voice.poll() is None, "Voice stopped before the final idle state"
            stop(voice)
            expected = [QUESTIONS[(100 + offset) % 4] for offset in range(4, len(clips))]
            assert Path("sentences").read_text(encoding="utf-8").splitlines() == expected
            logs = Path("voice.log").read_text(encoding="utf-8").splitlines()
            receipt = "Voice speech receipt 4073"
            playback_limit = "Voice stopped waiting for the local question player"
            assert logs.count(receipt) == len(expected) and set(logs) <= {receipt, playback_limit}, logs
            if playback_limit in logs:
                print(f"Voice kept the reply window open after {logs.count(playback_limit)} player wait limits")
            assert total_correct >= 19 and controls == 4, (total_correct, controls)
            print(f"PASS {total_correct} of 20 labeled replies and {controls} noise or silence replies")
            print(f"PASS {len(expected)} single sentence writes and decimal receipts at {SPEECH}")
            print("PASS forced files with speech device present and automatic files with it missing")
        except Exception:
            print(Path("voice.log").read_text(encoding="utf-8"), end="")
            raise
        finally:
            for process in reversed(processes):
                stop(process)


if __name__ == "__main__":
    main()
