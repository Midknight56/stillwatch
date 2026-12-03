# Stillwatch film

The film runs for 72 seconds. It uses one guest, one live phone page and three checks. Alex is the family member. Sam is the chosen contact.

| Film time | What you see and hear |
| --- | --- |
| 00:00 to 00:10 | The guest terminal shows its identity once, then Stillwatch starts and detects a fall. The family page changes from Checking to Family alert. |
| 00:10 to 00:15 | The same check replays from second two with its guest sound. Stillwatch asks, "Are you okay or do you need help?" |
| 00:15 to 00:25 | The vision process exits during the answer countdown. The guard keeps its deadline. The terminal shows the alert and the local relay receipt. The phone shows that same incident. |
| 00:25 to 00:39 | On a new check, Alex taps I'm OK on the family page. The page confirms the tap and the guard closes the incident. |
| 00:39 to 01:04 | Nobody answers the last check. The terminal shows the message the local inbox received for Sam. The phone shows the contact alert. |
| 01:04 to 01:12 | The final card shows the saved T6 and T8 results with their report times. |

The first ten seconds preview the recovery check. The replay keeps the pace of the original take. The question comes from the guest sound card. The phone frames come from the live family page. The terminal shows the guest's text in the order received.

The camera feeds the same standing and fall inputs used in the first film. The record shows three distinct checks. The first alert is acknowledged locally to start the next check. The family page offers OK while a check is open. The recorder taps it on Alex's behalf during the next check. The last check uses the local mail inbox and the address sam@example.com.

The T6 totals come from the [latest report with both T6 results](../evidence/gate-20261202-182208.md). The [newest report](../evidence/gate-20261202-190312.md) supplies T8. The card dates each result so the runs can be found.

## Record after the quiet window

Use PowerShell from the repository root. Follow [BUILD.md](../BUILD.md) for the kit and a fresh stock image. Use the headless browser and Python environment from the T7 web test. Install the film packages `ffmpeg`, `tesseract-ocr`, `python3-pil` and `fonts-dejavu-core` in WSL. The recorder uses the T4 sound files. Set `SW_VOICE_SOUND_DIR` in WSL if those files are outside the shared sound folder. Set `QVM_IMG` if the stock image is outside the default path.

```powershell
wsl.exe -d Ubuntu-24.04 -- bash -lc 'SW_TEST_PYTHON=$HOME/.venvs/sw-t7/bin/python bash film/make.sh record stillwatch-g1 take01'
wsl.exe -d Ubuntu-24.04 -- bash -lc 'bash film/make.sh render take01'
wsl.exe -d Ubuntu-24.04 -- bash -lc 'bash film/make.sh check take01'
```

Use a free machine name and a new take name each time. Set `SW_TEST_CHROME` in WSL if the browser is outside the T7 default path. The recorder checks for a free browser slot. It closes its guest and then saves the card's sound file.

Each take goes under `D:/Projects/qnx-entries/_data/stillwatch/film/`. The take keeps the terminal capture, original phone frames, guest WAV, captions, gate reports, movie and six stills. The check compares the movie sound and phone frames with the take. It checks the words in the key frames and checks each still against the movie.

Run the host checks with `bash film/make.sh test` in WSL. They render a test take with invented inputs and check that it has all six scenes. They also exercise missing or late receipts and silent sound. The live take is due after the quiet window.
