# Stillwatch voice 0.1

Copy `sw-voice`, `sw_msgs.py` from `src/common/` and the `audio/` folder to `/tmp/stillwatch/`. Make `sw-voice` executable. Install `whisper.cpp` on the guest. Fetch the model in WSL and copy it beside `sw-voice` as `ggml-tiny.en.bin`.

```bash
bash src/voice/fetch-model.sh /tmp/ggml-tiny.en.bin
```

Launch `/tmp/stillwatch/sw-voice` after the guard exposes `/dev/stillwatch`. Voice plays the recorded question `audio/recorded-question<N>.wav` with `aplay`. The four recordings are a calm human voice made with a speech service. If a recording is missing or cannot play, voice tries `/dev/speech/alert` and reads its receipt. When the device cannot accept a question, voice plays the older machine voice file `audio/question<N>.wav`. Set `--speech files` to skip the speech device. Use `--speech-device` to select another device path.

Quiet hours lower the question volume and never stop or delay a fall question or an alert.

Create `voice-replies/` beside the executable with permissions for the voice user only. Put a recorded reply there as `<incident>.wav`. Use mono, 16 bit, 16000 Hz audio of up to six seconds. Write to a temporary file and rename it into place when it is ready. The reply stays local. The guard gets only the incident number and the answer code. It owns the deadline when a file never arrives.

Keep `voice-progress` with the guard journal across restarts. It records the incident number and whether voice sent a reply. Voice records the question attempt before sending it so a restart cannot repeat it. The guard deadline still applies if voice stops before sending the question. Use a fresh progress file for a fresh guard journal.

Run T4 in WSL. It reuses the C4 recording recipe, including the Windows voices, and records the four local questions to a file for speech recognition. It uses a test guard and a test speech device on a disposable guest.

```bash
bash tests/target/t4-voice.sh
```

T4 also checks that the capture matches the four recordings, in order (`tests/check_voice.py`); the older machine voice fails that check. The four fallback files were built with eSpeak NG. To rebuild them in WSL with eSpeak NG and SoX, run `python3 -B src/voice/make-audio.py`.
