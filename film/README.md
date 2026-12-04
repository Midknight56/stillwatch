# Stillwatch film

[Watch the film](../evidence/film/stillwatch.mp4). It runs for 69 seconds. It shows a live Stillwatch run with pose reports from real video, the family page and the local setup page. Alex is the family member. Sam is the emergency contact.

| Film time | What you see and hear |
| --- | --- |
| 00:00 to 00:10 | The camera view shows real stock video: a person standing, then a different person falling from a sofa. The pose report changes from standing to lying. The check starts and the family page shows the same incident. Stillwatch asks if the person is OK while the check is active. |
| 00:10 to 00:18 | Vision stops. The demo kills the guard. The launch monitor restarts it. The guard reloads its journal, the file that saves the check. The same incident keeps its saved wait and alerts on time. The terminal shows the local receipt. The family page keeps the same incident badge and shows the alert. |
| 00:18 to 00:32 | Alex taps I'm OK on the family page during the next check. The page confirms the tap and the guard closes the incident. |
| 00:32 to 00:56 | Nobody answers the last check. The local inbox receives an email for Sam. The phone shows the emergency contact alert. |
| 00:56 to 01:01 | The local setup page shows contacts, room zones, quiet hours and waits. |
| 01:01 to 01:09 | The final card shows the saved T6 and T8 results and their report dates. |

The camera view is one clip from GMDCSA24, a public fall dataset under the MIT licence: a man walks, trips and falls forward ([licences](stock/LICENCES.md)). Stillwatch vision ran on the clip on the PC with the same code as the guest, and the body points and result drawn on the video are its real output for that frame ([results](stock/reports/)). The guest does not run vision in the film: the fixture sends the saved reports for the standing frame, the fall frame and 30 lying frames after it (`film-reports.csv`, `film-filler.csv`, made by `stock/build.py`). The phone shows the camera picture for each report: the same clip frame with the same body points (`pictures/`), put in place by the fixture just before its report, as vision does live. The phone, terminal and question run on the same clock. The question comes from the guest sound card. The inbox stays local.

The last card uses the [release test](../evidence/gate-20261203-163441.md), the same one the README quotes. The six stills are in [evidence/film](../evidence/film/). The [T6 stock result](../tests/target/t6-after-stock.txt) records 600 incidents with family alerts and preserved deadlines.

## Record a take

Use PowerShell from the repository root. Follow [BUILD.md](../BUILD.md) for the kit and a fresh stock image. Use the browser and Python environment from the T7 web test. Install the film packages listed in the commands in WSL. The recorder uses the T4 sound files. Set `SW_VOICE_SOUND_DIR` in WSL if those files are outside the shared sound folder. Set `QVM_IMG` if the stock image is outside the default path.

```powershell
wsl.exe -d Ubuntu-24.04 -- bash -lc 'sudo apt install ffmpeg tesseract-ocr python3-pil fonts-dejavu-core'
wsl.exe -d Ubuntu-24.04 -- bash -lc 'SW_TEST_PYTHON=$HOME/.venvs/sw-t7/bin/python bash film/make.sh record stillwatch-g31 take01'
wsl.exe -d Ubuntu-24.04 -- bash -lc 'bash film/make.sh render take01'
wsl.exe -d Ubuntu-24.04 -- bash -lc 'bash film/make.sh check take01'
```

Use a free machine name and a new take name each time. Set `SW_TEST_CHROME` in WSL if the browser is outside the usual path. The recorder checks for a free browser slot. It closes its guest and saves the card's sound file.

The text bar shows the spoken lines in [narration.srt](../evidence/film/narration.srt). Each line stays until the next one starts, and no line crosses a scene edge. The narrator voice is mixed in after the check, in the quiet gaps around the device question.

Each take goes under `D:/Projects/qnx-entries/_data/stillwatch/film/`. The take keeps the original captures, captions, gate reports, movie and stills. The check compares the movie sound and panels with their sources. It reads the words in key frames and checks each still against the movie.

Run the host checks with `bash film/make.sh test` in WSL. They render and check a take with invented inputs.
