# Stillwatch design, 0.1

Stillwatch watches for a possible fall at home. A local guard asks the person first. If the person asks for help or the answer window closes, it alerts the family. If nobody replies, it alerts the emergency contact the family chose. The judge path costs nothing.

## Six parts

| Part | Job | Camera pixels | Network |
| --- | --- | --- | --- |
| `sw-camera` | Read the configured home camera stream. Publish the newest frame in memory. | Write | Camera input only |
| `sw-vision` | Estimate 33 body points. Report posture, object use, confidence and a floor fall. Write the family page picture. | Read | Deny |
| `sw-guard` | Own the state, timer, incident and journal. Run above the vision priority. | Deny | Deny |
| `sw-voice` | Read the question state. Speak locally. Send FINE, HELP or NONE for this incident. | Deny | Deny |
| `sw-notify` | Read alerts. Deliver the selected level. Return a family acknowledgement. | Deny | Allow relay access |
| `sw-web` | Show the newest camera picture, timeline, setup and alert history. Accept an OK button. | Deny the frame area. Read the picture file vision writes. | Allow family page access |

Camera input brings pictures in. The camera part needs this exception to receive its local stream. The family page sends one picture out: a square cut around the body from the newest frame vision read, 360 pixels wide, with the body points vision found drawn on it. Vision writes it to `/tmp/stillwatch/run/picture/camera.jpg` at most twice a second and on every fall. Each picture replaces the last. Vision gives each picture to the web user with mode 0600, so only web can read it. Only camera and vision share the private frame area. The web part reads only the picture file. Floor, bed and sofa setup uses local coordinates. Any still picture used for setup stays on the local camera side. The family page can draw zones over a diagram.

## Local records

`include/sw_msgs.h` defines all members and codes. `src/common/sw_msgs.py` mirrors the same bytes. The first 16 bytes give length, kind, version, count and guest monotonic time in milliseconds. A monotonic clock moves forward regardless of changes to the clock on the wall. Each device read returns one current snapshot. Repeated reads do not consume an alert. One write carries exactly one record.

| Code | Record | Bytes | Producer to consumer | Path |
| ---: | --- | ---: | --- | --- |
| 1 | Frame ready | 24 | Camera to vision | `/tmp/stillwatch/frame-ready`, a private named pipe |
| 2 | Pose report | 152 | Vision to guard | Write `/dev/stillwatch` |
| 3 | State with last report | 192 | Guard to voice or web | Read `/dev/stillwatch` |
| 4 | Alert level and incident | 32 | Guard to notify | Read `/dev/stillwatch-alert` |
| 5 | Answer with incident | 32 | Voice, OK button or notify to guard | Write `/dev/stillwatch` |

The production camera owns one shared memory slot, `/sw-frame`. A frame record precedes up to 2 MiB of JPEG data. The writer takes the named semaphore `/sw-frame-lock` with a try operation. It skips a busy slot. It replaces the header and bytes, releases the lock, then sends one complete note without blocking. A full pipe drops the note. Vision takes the same lock, checks the note against the slot header, copies the current bytes to private memory, and releases the lock before inference. It discards a replaced frame. The launcher restarts the pair and recreates the shared resources if a process dies holding the lock. T0 uses notes with zero dimensions and no image payload.

Reports retain the capture count and time. Compare capture time first, then count for captures in the same millisecond. Drop duplicates, older captures and future stamps. A fresh but unsure report makes the state UNKNOWN. Old reports cannot refresh the timer. Each missing point has both coordinates set to 65535.

## Guard decisions

```text
NORMAL          + fresh floor fall          -> CHECKING
NORMAL          + no fresh confident pose   -> UNKNOWN
UNKNOWN         + fresh ordinary pose       -> NORMAL
UNKNOWN         + fresh floor fall          -> CHECKING
UNKNOWN         + quiet deadline            -> CHECKING
CHECKING        + FINE                      -> NORMAL
CHECKING        + HELP or answer deadline   -> ALERT FAMILY
ALERT FAMILY    + reply deadline            -> ALERT EMERGENCY CONTACT
EITHER ALERT    + matching acknowledgement  -> NORMAL
```

Start in UNKNOWN. The default freshness window is 2 seconds. Quiet time is 10 seconds. The answer window is 15 seconds. The family reply window is 60 seconds. These are prototype settings. They are not clinical thresholds. New unsure observations do not restart quiet time. A fresh observation needs a known posture and at least 60 percent confidence. Check the deadline before using an input at that same instant. A reply carries the open incident number. NONE leaves the answer window running. After resolution, reevaluate freshness. A missing report starts a new quiet window. The full transition table is in `src/guard/core/states.h`.

The guard never asks vision to reply. A timer can advance an incident when vision stops. The family page and notifier read small records. Local delivery uses an incident and level as the duplicate check. Package 1-B persists the incident counter, current phase and alert for recovery.

The guard sets its dispatch thread to round robin priority 18 before opening the devices and arming the timer. This keeps the launcher's release value and puts deadline work above vision at 8 and the notifier at 12. Round robin lets other ready threads at the same priority take a turn. The journal writer stays at priority 10 because writing the file can wait. The live checkpoint is already visible when the writer receives the update. The guard channel keeps its own priority when clients send messages. The `--test-low-priority` switch sets only the dispatch thread to 8.

T9 runs both guard settings in one guest. A test load at priority 16 shares the guard's virtual CPU. The load leaves short gaps while scripted vision reports the fall. The test stops vision with `SIGSTOP` after the guard opens the incident. The load then runs continuously across the deadline and receipt limit. The notifier and local relay can run on the other virtual CPU. The elapsed time starts at the scripted fall frame and ends when the local relay receives the matching signed family alert from the notifier. Both use the guest's monotonic clock. The test allows 750 ms after the 5,000 ms answer window for receipt. The 99th percentile uses the nearest rank among received alerts.

## Product decisions and present scope

Use the packaged Python pose model and a four CPU guest for pose checks. A fast descent that ends still on the floor can trigger a check. Lying on the bed or sofa alone cannot. Use synthetic labeled clips for testing. The guard alone decides when to alert.

For speech, open `/dev/speech/alert` for reading and writing. Write one UTF8 sentence of at most 512 bytes, without a NUL, CR or embedded LF. Read the decimal request number followed by LF. This device belongs to a separate speech project. Four fixed local sound files provide the fallback. Sound goes to files in tests. No speech library is linked. A whole word “help” takes priority over an acknowledgement.

The phone path uses a free local relay for judges and a server cap for any hosted relay. There is no paid phone service or automatic call to a public emergency number.

T0 runs four parts under the system launch monitor. It exercises a frame note, two scripted reports, the answer deadline and a local alert log. The other states, journal recovery, real pose, voice, contact delivery, family page and full policy each have their own work package. See [privacy](PRIVACY.md) and [build instructions](BUILD.md).
