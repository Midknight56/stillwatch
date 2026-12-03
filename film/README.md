# Stillwatch film

The film is 20 seconds of one live guest terminal. It opens after boot and file copy. It shows the prompt, the guest identity and a real fall check. There is no title card or sound.

| Clip | Seconds | What the live terminal shows | Guest command or action | Caption |
| --- | --- | --- | --- | --- |
| 01. Fall and alert | 0 to 10 | A fresh guest starts Stillwatch. Standing changes to a scripted fall. The guard starts a check and raises the family alert while vision is paused. | `uname -a` once, then `sh /tmp/stillwatch-film/demo.sh`. The demo script starts the product, feeds the two pose inputs and pauses vision once it sees the check. | A scripted fall starts a check. The guard alerts with vision paused. |
| 02. Receipt | 10 to 20 | The same terminal shows the local relay receipt for that incident. | The same demo script reads the local relay after the alert. | The local relay receives one family alert for this check. |

The pose values come from the packaged fall fixture. The camera process sends its frame notices, and the vision process reads the scripted poses. The guard and sender run on the guest. The guest uses a five second answer wait and sends to a local test relay. The relay counts the signed alert. No home footage, voice recording or real contact is used.

## After the quiet window

Use PowerShell from the repository root. Follow [BUILD.md](../BUILD.md) for the kit and fresh stock image. In WSL install `ffmpeg`, `tesseract-ocr`, `python3-pil` and `fonts-dejavu-core` if they are missing. Set `QVM_IMG` in the WSL environment if the image is outside the default path.

```powershell
wsl.exe -d Ubuntu-24.04 -- bash -lc 'bash film/make.sh record stillwatch-g1 take01'
wsl.exe -d Ubuntu-24.04 -- bash -lc 'bash film/make.sh render take01'
wsl.exe -d Ubuntu-24.04 -- bash -lc 'bash film/make.sh check take01'
```

Use a free machine name and a new take name when recording again. The recorder closes the named guest when it exits. Render and check use the saved take. They open no guest or window.

Each take goes under `D:/Projects/qnx-entries/_data/stillwatch/film/`. It holds `terminal.raw`, `terminal.json`, a copy of the planned captions, `stillwatch.mp4` and three stills. The renderer keeps the text and its order. It holds the last frame to the end of the film. The check reads the terminal receipts, verifies the movie length, reads text from the stills and compares each still with its frame in the movie.

Run the host tests during the quiet window with `bash film/make.sh test` in WSL. They use made up terminal text in temporary files.
