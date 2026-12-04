# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Read the take and link the film scenes to live receipts."""

from dataclasses import dataclass, replace
import json
import math
from pathlib import Path
import re

from PIL import Image

from layout import PHONE_SIZE, SETUP_SIZE
from sound import Question, first_question, recorded_reply


FPS = 20
SIZE = (1280, 720)
# The film is drawn at SIZE and scaled up to OUTPUT_SIZE when it is encoded.
OUTPUT_SIZE = (1920, 1080)
PHONE_AT = (824, 56)
SETUP_PANEL_SIZE = (round(SETUP_SIZE[0] * PHONE_SIZE[1] / SETUP_SIZE[1]), PHONE_SIZE[1])
SETUP_AT = ((SIZE[0] - SETUP_PANEL_SIZE[0]) // 2, PHONE_AT[1])
UNWANTED = re.compile(
    r"\b(?:ffmpeg|tesseract|playwright|qvm|l[1-9]-sol-\w+|"
    r"lane [0-9]+|worker [0-9]+|simulated|sample|fake)\b", re.IGNORECASE,
)
STAMP = r"(\d\d):(\d\d):(\d\d),(\d{3})"
SCENES = ("01-opening", "02-recovery", "03-phone-ok", "04-inbox", "05-setup", "06-gate")
RECOVERY_START = 10
RECOVERY_END = 18
SPOKEN_SCENE = "03-spoken-ok"
SPOKEN_CAPTION = "A recorded reply played into the guest says I'm OK. The family page returns to Normal."


@dataclass(frozen=True)
class Caption:
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Plan:
    terminal: list
    phone: list
    captions: list
    stills: dict
    gate: list
    question: Question
    question_at: float
    setup: Path
    recovery_incident: str
    reply: Question | None
    reply_at: float | None
    reply_incident: str


def milliseconds(fields):
    hours, minutes, seconds, fraction = map(int, fields)
    if minutes >= 60 or seconds >= 60:
        raise ValueError("Invalid caption time")
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + fraction


def read_captions(path):
    captions = []
    for index, block in enumerate(path.read_text(encoding="utf-8").strip().split("\n\n"), 1):
        lines = block.splitlines()
        if len(lines) != 3 or lines[0] != str(index):
            raise ValueError("Use one line per numbered caption")
        match = re.fullmatch(f"{STAMP} --> {STAMP}", lines[1])
        if not match:
            raise ValueError("Invalid caption time")
        start = milliseconds(match.groups()[:4])
        end = milliseconds(match.groups()[4:])
        if (start != (captions[-1].end if captions else 0) or end <= start
                or start % (1000 // FPS) or end % (1000 // FPS)):
            raise ValueError("Captions must cover the film on frame boundaries")
        if not lines[2] or UNWANTED.search(lines[2]):
            raise ValueError("Invalid caption text")
        captions.append(Caption(start, end, lines[2]))
    if (len(captions) != len(SCENES) or captions[0].end != RECOVERY_START * 1000
            or captions[1].end != RECOVERY_END * 1000
            or captions[-2].end - captions[-2].start != 5_000
            or not 60_000 <= captions[-1].end <= 100_000):
        raise ValueError("Plan six scenes with recovery from 10 to 18 seconds and five seconds for setup")
    return captions


def read_events(path, fields, text_fields):
    events = json.loads(path.read_text(encoding="utf-8"))
    previous = 0
    if not isinstance(events, list) or not events:
        raise ValueError(f"No capture in {path.name}")
    for event in events:
        if not isinstance(event, list) or len(event) != fields:
            raise ValueError(f"Invalid event in {path.name}")
        second, *values = event
        if (type(second) not in (int, float) or not math.isfinite(second)
                or second < previous or any(not isinstance(value, str) for value in values[:text_fields])):
            raise ValueError(f"Invalid event in {path.name}")
        previous = second
    return events


class TerminalProof:
    def __init__(self, events):
        self.events = events
        self.raw = "".join(chunk for _, chunk in events)
        if (UNWANTED.search(self.raw)
                or any(not char.isprintable() and char not in "\r\n\t\b" for char in self.raw)):
            raise ValueError("Blocked text in the terminal capture")
        self.offset = 0

    def line(self, pattern, error):
        # The guest can echo a typed line as "\r\r\n", so allow more than one carriage return.
        found = re.compile(rf"(?m)^(?:{pattern})\r*$").search(self.raw, self.offset)
        if not found:
            raise ValueError(error)
        self.offset = found.end()
        remaining = self.offset
        for second, chunk in self.events:
            remaining -= len(chunk)
            if remaining <= 0:
                return second, found.groups()
        raise ValueError(error)


def read_phone(path):
    events = read_events(path, 7, 5)
    frames = []
    seen = set()
    for second, name, phase, incident, feedback, posture, picture in events:
        image_path = path.parent / name
        if (not re.fullmatch(r"phone/[0-9]{4}\.png", name) or name in seen
                or not re.fullmatch(r"[0-9]{0,20}", incident)
                or UNWANTED.search(f"{phase} {feedback} {posture}")
                or not isinstance(picture, str) or not re.fullmatch(r"[0-9]{0,9}", picture)):
            raise ValueError("Invalid phone frame")
        with Image.open(image_path) as image:
            if image.format != "PNG" or image.size != PHONE_SIZE:
                raise ValueError("Unexpected phone image format")
        seen.add(name)
        frames.append((second, image_path, phase, incident, feedback, posture, picture))
    return frames


def phone_match(frames, phase, incident, after, before, error, feedback=None):
    for second, _, label, live_id, response, *_ in frames:
        if (after <= second < before and label == phase and live_id == incident
                and (feedback is None or response == feedback)):
            return second
    raise ValueError(error)


def evidence_rows(path):
    return {
        fields[0]: (fields[2], fields[3])
        for row in path.read_text(encoding="utf-8").splitlines() if row.startswith("|")
        if len(fields := [part.strip() for part in row.strip("|").split("|", 3)]) == 4
    }


def read_gate(directory):
    reports = sorted(directory.glob("gate-*.md"), reverse=True)
    family = re.compile(r"PASS (\d+) distinct incidents, family alerts and preserved deadlines")
    t6 = None
    for path in reports:
        rows = evidence_rows(path)
        stock, secure = (rows.get(f"T6 {image}", ("", "")) for image in ("stock", "secure"))
        if stock[0] == secure[0] == "PASS":
            counts = [family.search(row[1]) for row in (stock, secure)]
            if all(count and count[1] == "600" for count in counts):
                t6 = path
                break
    if not reports or t6 is None:
        raise ValueError("Missing passing T6 gate receipts for both images")
    status, receipt = evidence_rows(reports[0]).get("T8", ("", ""))
    load = re.search(r"PASS T8 (\d+) falls, at least (\d+) camera frames and (\d+) vision reports per fall", receipt)
    error = re.search(r"99th percentile (\d+), highest (\d+)", receipt)
    if status != "PASS" or not load or not error:
        raise ValueError("Missing T8 gate receipts in the newest report")
    return [
        ("T6 stock image", "600 of 600 alerts on time", report_stamp(t6)),
        ("T6 secure image", "600 of 600 alerts on time", report_stamp(t6)),
        ("T8 under vision load", f"{int(load[1]):,} falls", report_stamp(reports[0])),
        ("Stillwatch countdown error", f"99th percentile {error[1]} ms. Highest {error[2]} ms.", ""),
        ("Per fall", f"At least {load[2]} camera frames and {load[3]} vision reports", ""),
    ]


def report_stamp(path: Path):
    match = re.fullmatch(r"gate-\d{4}(\d\d)(\d\d)-(\d\d)(\d\d)\d\d\.md", path.name)
    if not match:
        raise ValueError("Invalid gate report date")
    month, day, hour, minute = match.groups()
    names = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    return f"{int(day)} {names[int(month) - 1]}, {hour}:{minute}"


def proof_times(events, phone, *, spoken=False):
    terminal = TerminalProof(events)
    terminal.line(r"QNX# uname -a", "Show the guest identity")
    if terminal.raw.count("QNX# uname -a") != 1:
        raise ValueError("Show the guest identity once")
    terminal.line(r"QNX [^\r\n]+", "Show the guest identity")
    terminal.line(r"Starting Stillwatch", "Show Stillwatch starting")
    terminal.line(r"report \d+ LYING", "Show the fall report")
    checking, (incident,) = terminal.line(r"state ([1-9]\d*) CHECKING", "Show the fall check")
    question, _ = terminal.line(r"Question playback started", "Show the live question")
    vision_exit, _ = terminal.line("Vision process exited", "Show that vision exited")
    killed, (old_pid,) = terminal.line(r"Guard killed with SIGKILL: PID ([1-9]\d*)", "Show the guard kill")
    terminal.line("slm: Component 'sw-guard': repair restart", "Show the launch monitor repair log")
    _, (new_pid,) = terminal.line(r"Launch monitor restarted guard: PID ([1-9]\d*)",
                                  "Show the launch monitor restart")
    if old_pid == new_pid:
        raise ValueError("Show a replacement guard with a different process ID")
    reload_at, _ = terminal.line(f"Guard reloaded journal: incident {incident}",
                                 "Show the journal reload for the same incident")
    terminal.line(r"Answer countdown: [1-9]\d* s", "Show the countdown after the guard restarts")
    alert, _ = terminal.line(f"state {incident} ALERT_FAMILY", "Show the alert for the same incident")
    terminal.line(r"Answer deadline met: saved wait [1-9]\d* s", "Show the saved answer deadline met")
    terminal.line(f"alert {incident} FAMILY", "Show the sender alert for the same incident")
    receipt, _ = terminal.line(f"Local family alert receipt: incident {incident}", "Show the local relay receipt")
    if not RECOVERY_START <= vision_exit <= killed <= receipt < RECOVERY_END:
        raise ValueError("Show the guard recovery between 10 and 18 seconds")
    arrival = phone_match(phone, "Family alert", incident, alert - 0.5, RECOVERY_END,
                          "Show the phone alert in the recovery scene")
    fall_picture = next(((second, picture) for second, _, label, live_id, _, posture, picture in phone
                         if checking - 0.5 <= second < RECOVERY_START and label == "Checking"
                         and live_id == incident and posture == "Lying" and picture), None)
    first_pose = fall_picture and fall_picture[0]
    if first_pose is None:
        raise ValueError("Show the live fall pose and phone check before the alert")
    phone_match(phone, "Checking", incident, reload_at, arrival,
                "Show the phone check through the guard restart")
    if any((label, live_id) != ("Checking", incident)
           for second, _, label, live_id, *_ in phone if first_pose <= second < arrival):
        raise ValueError("Keep the phone check through the guard restart for the same incident")
    # The phone must show a camera picture of the person standing, then a newer one of the fall.
    if not any(second < first_pose and posture == "Standing" and picture
               and int(picture) < int(fall_picture[1])
               for second, _, _, _, _, posture, picture in phone):
        raise ValueError("Show the standing pose before the fall")
    terminal.line(f"Local alert acknowledged: incident {incident}", "Show the local alert acknowledgement")
    second, (ok_id,) = terminal.line(r"state ([1-9]\d*) CHECKING", "Show the next check")
    reply_at = None
    if spoken:
        reply_at, _ = terminal.line(f"Recorded reply placed: incident {ok_id}",
                                    "Show the recorded reply for the same incident")
        answer_at, _ = terminal.line(f"Answer FINE: incident {ok_id}",
                                     "Show the guard accept FINE for the same incident")
        terminal.line("state 0 NORMAL", "Show the guard return to Normal")
        if answer_at >= second + 7:
            raise ValueError("Show the spoken OK inside the seven second answer window")
    closed, _ = terminal.line(f"Guard closed incident {ok_id}", "Show the guard close the check")
    phone_match(phone, "Checking", ok_id, second - 0.5, closed, "Show the open phone check")
    third, (mail_id,) = terminal.line(r"state ([1-9]\d*) CHECKING", "Show the last check")
    if spoken:
        if any(feedback for at, _, _, _, feedback, *_ in phone if second - 0.5 <= at < third):
            raise ValueError("Show Normal after the recorded reply with no phone answer")
        ok = phone_match(phone, "Normal", "", closed - 0.5, third,
                         "Show the family page return to Normal", feedback="")
    else:
        ok = next((at for at, _, phase, live_id, feedback, *_ in phone
                   if closed - 0.5 <= at < third and not live_id
                   and phase in ("Normal", "Unknown") and feedback == "Your OK was received."), None)
    if ok is None or len({incident, ok_id, mail_id}) != 3:
        raise ValueError("Show the phone OK on a separate check")
    terminal.line(f"state {mail_id} ALERT_FAMILY", "Show the last family alert")
    contact, _ = terminal.line(f"state {mail_id} ALERT_CONTACT", "Show the contact escalation")
    terminal.line(f"Local inbox: incident {mail_id}", "Show the local inbox for the last incident")
    terminal.line(r"To: sam@home\.local", "Show the chosen contact in the local inbox")
    terminal.line(r"Subject: Stillwatch alert", "Show the live local inbox subject")
    mail, _ = terminal.line(r"The family did not answer a Stillwatch alert\.[^\r\n]*", "Show the live local inbox message")
    contact_page = phone_match(phone, "Emergency contact alert", mail_id, contact - 0.5, 100,
                               "Show the contact alert on the phone")
    return (first_pose, question, max(arrival, receipt), max(closed, ok),
            max(contact_page, mail), incident, reply_at, ok_id)


def load(capture, captions):
    events = read_events(capture, 2, 1)
    captions = read_captions(captions)
    phone = read_phone(capture.parent / "phone.json")
    reply_path = capture.parent / "spoken-reply.wav"
    spoken = reply_path.is_file()
    live = proof_times(events, phone, spoken=spoken)
    question = first_question(capture.parent / "guest.wav")
    reply = recorded_reply(reply_path, question.params) if spoken else None
    gate = read_gate(capture.parent / "gate")
    setup = capture.parent / "setup.png"
    with Image.open(setup) as image:
        if image.format != "PNG" or image.size != SETUP_SIZE:
            raise ValueError("Unexpected setup.png image format")
    if phone[0][0] > 0 or phone[-1][0] < captions[-2].start / 1000 - 1:
        raise ValueError("Capture the phone from the opening through the live scenes")
    first_pose, question_at, recovery, ok, inbox, incident, reply_at, ok_id = live
    if question_at + question.seconds > captions[0].end / 1000:
        raise ValueError("Keep the complete live question in the opening")
    film_times = [max(first_pose, question_at), max(recovery, captions[1].start / 1000),
                  ok, inbox, captions[-2].start / 1000 + 1, captions[-1].start / 1000 + 1]
    scenes = SCENES
    if spoken:
        caption = captions[2]
        if not caption.start / 1000 <= reply_at <= ok or reply_at + reply.seconds > caption.end / 1000:
            raise ValueError("Keep the complete recorded reply in the spoken OK scene")
        captions[2] = replace(caption, text=SPOKEN_CAPTION)
        scenes = (*SCENES[:2], SPOKEN_SCENE, *SCENES[3:])
    stills = {}
    for index, (name, second, caption) in enumerate(zip(scenes, film_times, captions)):
        frame = math.ceil(second * FPS) + 1
        if not caption.start * FPS <= frame * 1000 < caption.end * FPS:
            raise ValueError(f"Show the live proof during scene {index + 1}")
        stills[name] = frame
    return Plan(events, phone, captions, stills, gate, question, question_at, setup, incident,
                reply, reply_at, ok_id)
