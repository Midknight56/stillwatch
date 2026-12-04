# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
import io
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

VOICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(VOICE.parent / "common"))
import sw_msgs as wire


class IncidentTest(unittest.TestCase):
    def test_one_question_and_one_linked_reply_for_repeated_snapshots(self):
        entry = VOICE / "sw-voice"
        self.assertTrue(entry.is_file(), "CHECKING has no voice program to ask and reply")
        voice = runpy.run_path(str(entry))
        asked = []
        answers = []
        handler = voice["Voice"](asked.append, lambda incident, deadline: wire.FINE,
                                 lambda: (wire.CHECKING, 701, 3000),
                                 lambda incident, reply: answers.append((incident, reply)),
                                 now=lambda: 1000)
        handler.poll()
        handler.poll()
        self.assertEqual(asked, [(701, 3000)])
        self.assertEqual(answers, [(701, wire.FINE)])

    def test_late_answer_is_not_sent_to_the_next_incident(self):
        voice = runpy.run_path(str(VOICE / "sw-voice"))
        snapshot = iter([(wire.CHECKING, 701, 3000), (wire.CHECKING, 702, 4000)])
        answers = []
        handler = voice["Voice"](lambda check: None, lambda incident, deadline: wire.HELP,
                                 lambda: next(snapshot), lambda *answer: answers.append(answer),
                                 now=lambda: 1000)
        handler.poll()
        self.assertFalse(answers)

    def test_restart_waits_for_clip_without_repeating_question(self):
        voice = runpy.run_path(str(VOICE / "sw-voice"))
        asked = []
        answers = []
        replies = iter([None, wire.NONE])
        with tempfile.TemporaryDirectory() as folder:
            progress = voice["Progress"](Path(folder) / "progress")

            def handler():
                return voice["Voice"](asked.append, lambda incident, deadline: next(replies),
                                      lambda: (wire.CHECKING, 701, 3000),
                                      lambda *answer: answers.append(answer), now=lambda: 1000,
                                      progress=progress.load(), save=progress.save)

            handler().poll()
            handler().poll()
            handler().poll()
        self.assertEqual(asked, [(701, 3000)])
        self.assertEqual(answers, [(701, wire.NONE)])

    def test_whole_help_takes_priority(self):
        classify = runpy.run_path(str(VOICE / "sw-voice"))["classify"]
        for line, expected in [("I’m fine, but help!", wire.HELP), ("HELP.", wire.HELP),
                               ("I'm okay, thanks.", wire.FINE), ("helpless", wire.NONE),
                               ("help2", wire.NONE), ("he'lp", wire.NONE), ("[BLANK_AUDIO]", wire.NONE),
                               ("I'm not fine.", wire.NONE)]:
            with self.subTest(line=line):
                self.assertEqual(classify(line), expected)

    def test_local_question_leaves_time_to_read_the_reply(self):
        voice = runpy.run_path(str(VOICE / "sw-voice"))
        ask = voice["ask"]
        for deadline in (15000, 3000):
            with self.subTest(deadline=deadline):
                now = 0
                answers = []

                def stalled_player(argv, *, timeout, check):
                    nonlocal now
                    now += int(timeout * 1000)
                    raise subprocess.TimeoutExpired(argv, timeout)

                def question(check):
                    ask(0, VOICE / "audio", None, "aplay", check[1])

                handler = voice["Voice"](question, lambda incident, stop: wire.FINE,
                                         lambda: (wire.CHECKING, 701, deadline),
                                         lambda *answer: answers.append(answer), now=lambda: now)
                with patch.dict(ask.__globals__, {"time_left": lambda stop: (stop - now) / 1000}), \
                     patch.object(subprocess, "run", side_effect=stalled_player) as player, \
                     patch("sys.stderr", new_callable=io.StringIO):
                    handler.poll()
                    handler.poll()
                player.assert_called_once()
                self.assertEqual(player.call_args.kwargs["timeout"], min(deadline / 1000, 5))
                self.assertEqual(answers, [(701, wire.FINE)] if deadline > 5000 else [])

    def test_quiet_question_uses_speech_if_the_local_player_cannot_start(self):
        voice = runpy.run_path(str(VOICE / "sw-voice"))
        ask = voice["ask"]
        sent = []

        def send(path, sentence):
            sent.append((path, sentence))
            return True

        with patch.dict(ask.__globals__, {"time_left": lambda deadline: 5, "send_sentence": send}), \
             patch.object(subprocess, "run", side_effect=FileNotFoundError("test player")), \
             patch("sys.stderr", new_callable=io.StringIO):
            ask(0, VOICE / "audio", "/dev/test-speech", "test-player", 5000, quiet=True)
        self.assertEqual(sent, [("/dev/test-speech", voice["QUESTIONS"][0])])


    def test_recorded_voice_plays_before_speech_device_and_machine_voice(self):
        voice = runpy.run_path(str(VOICE / "sw-voice"))
        ask = voice["ask"]
        sent = []
        played = []

        def send(path, sentence):
            sent.append(sentence)
            return True

        def player(argv, *, timeout, check):
            played.append(Path(argv[-1]))

        for question in range(len(voice["QUESTIONS"])):
            with self.subTest(question=question + 1),                  patch.dict(ask.__globals__, {"time_left": lambda deadline: 5, "send_sentence": send}),                  patch.object(subprocess, "run", side_effect=player):
                ask(question, VOICE / "audio", "/dev/test-speech", "test-player", 5000)
            self.assertEqual(played[-1], VOICE / "audio" / f"recorded-question{question + 1}.wav")
        self.assertEqual(sent, [])

    def test_machine_voice_is_only_the_fallback_for_a_missing_recording(self):
        voice = runpy.run_path(str(VOICE / "sw-voice"))
        ask = voice["ask"]
        played = []
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder)
            (audio / "question1.wav").write_bytes((VOICE / "audio" / "question1.wav").read_bytes())
            with patch.dict(ask.__globals__, {"time_left": lambda deadline: 5}),                  patch.object(subprocess, "run", side_effect=lambda argv, **kw: played.append(Path(argv[-1]))):
                ask(0, audio, None, "test-player", 5000)
            self.assertEqual(played, [audio / "question1.wav"])

    def test_recordings_fit_the_local_player(self):
        import wave
        voice = runpy.run_path(str(VOICE / "sw-voice"))
        for question in range(len(voice["QUESTIONS"])):
            path = VOICE / "audio" / f"recorded-question{question + 1}.wav"
            with self.subTest(path=path.name), wave.open(str(path), "rb") as clip:
                self.assertEqual((clip.getframerate(), clip.getnchannels(), clip.getsampwidth()), (48000, 2, 2))
                self.assertLess(clip.getnframes() / clip.getframerate(), voice["LOCAL_PLAY_LIMIT"] - 1)


    def test_capture_check_tells_the_recorded_voice_from_the_machine_voice(self):
        import wave
        sys.path.insert(0, str(VOICE / "tests"))
        import check_voice

        def capture(prefix, target):
            with wave.open(str(target), "wb") as out:
                out.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
                for question in range(1, 5):
                    with wave.open(str(VOICE / "audio" / f"{prefix}question{question}.wav"), "rb") as clip:
                        out.writeframes(clip.readframes(clip.getnframes()))
                    out.writeframes(bytes(4 * 48000))

        with tempfile.TemporaryDirectory() as folder:
            recorded, machine = Path(folder) / "recorded.wav", Path(folder) / "machine.wav"
            capture("recorded-", recorded)
            capture("", machine)
            self.assertTrue(all(score > 0.95 for score in
                                check_voice.check(recorded, VOICE / "audio")))
            with self.assertRaisesRegex(ValueError, "does not match the recorded voice"):
                check_voice.check(machine, VOICE / "audio")


if __name__ == "__main__":
    unittest.main()
