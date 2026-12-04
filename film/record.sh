#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -eo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"
machine=$1
take=$2
qvm=$root/tools/qvm
browser=${SW_TEST_CHROME:-$HOME/.cache/qnx-browser/chrome-headless-shell-linux64/chrome-headless-shell}
runner=${SW_TEST_PYTHON:-python3}
sound=${SW_VOICE_SOUND_DIR:-/mnt/d/Projects/qnx-entries/_shared/sound}
sound_driver=$sound/x86_64/sndrv-ctrl-virtio_snd.so
sound_setup=$sound/io_snd_virtio.conf
reply=${SW_FILM_REPLY:-}

[[ -x "$browser" ]] || { echo 'Set SW_TEST_CHROME to the headless browser'; exit 2; }
"$runner" -c 'import playwright.sync_api' || { echo 'Set SW_TEST_PYTHON to Python with Playwright'; exit 2; }
python3 -c 'import PIL'
[[ -r "$sound_driver" && -r "$sound_setup" ]] || { echo 'Set SW_VOICE_SOUND_DIR to the T4 sound files'; exit 2; }
source "$HOME/qnx800/qnxsdp-env.sh" >/dev/null
set -u
umask 077
mkdir -p -- "$(dirname -- "$take")"
mkdir -- "$take"
work=$(mktemp -d)
owned=0
machine_active() {
    "$qvm" list | awk -v name="$machine" '$1 == name && $2 == "active" {active=1} END {exit !active}'
}
stop_machine() {
    "$qvm" down "$machine" >>"$take/down.log" 2>&1 || return 1
    if machine_active; then
        echo 'The recording machine is still active.' >&2
        return 1
    fi
    owned=0
}
cleanup() {
    local result=$?
    if (( owned )); then stop_machine || result=1; fi
    rm -rf -- "$work"
    exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

exec 8>"${TMPDIR:-/tmp}/stillwatch-film-$machine.lock"
flock -n 8 || { echo 'A recording already owns this machine name.' >&2; exit 1; }
if machine_active; then
    echo 'Choose a machine name that is free.' >&2
    exit 1
fi
active=$("$qvm" list | awk '$2 == "active" {count++} END {print count+0}')
(( active <= 10 )) || { echo 'Wait for a free test machine slot.' >&2; exit 1; }
exec 9>/tmp/qnx-browser.lock
flock -n 9 || { echo 'Choose a free browser slot.' >&2; exit 1; }
free_kb=$(powershell.exe -NoProfile -NonInteractive -Command '(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory' | tr -d '\r')
[[ "$free_kb" =~ ^[0-9]+$ ]] && (( free_kb >= 16 * 1024 * 1024 )) ||
    { echo 'The recording needs 16 GB of free Windows memory'; exit 1; }
if pgrep -f '[c]hrome-headless-shell' >/dev/null; then
    echo 'Choose a free browser slot.' >&2
    exit 1
fi

mkdir "$take/gate"
cp evidence/gate-*.md "$take/gate/"
cp evidence/film/captions.srt "$take/captions.srt"
cp evidence/film/narration.srt "$take/narration.srt"
if [[ -n "$reply" ]]; then
    [[ -f "$reply" && -r "$reply" ]] || { echo 'Set SW_FILM_REPLY to a readable WAV file'; exit 2; }
    ffmpeg -nostdin -v error -i "$reply" -map 0:a:0 -ac 1 -ar 16000 -c:a pcm_s16le "$work/spoken-reply.wav"
    PYTHONPATH=film python3 -B -c 'from sound import recorded_reply; import sys; recorded_reply(sys.argv[1], (1, 2, 16000))' "$work/spoken-reply.wav"
    cp -- "$work/spoken-reply.wav" "$take/spoken-reply.wav"
    bash src/voice/fetch-model.sh "$work/ggml-tiny.en.bin"
fi
PYTHONPATH=film python3 -B -c 'from pathlib import Path; from sys import argv; from timeline import read_gate; read_gate(Path(argv[1]))' "$take/gate"
if ! make TARGET="$work/parts" qnx >"$take/build.log" 2>&1; then
    echo 'See build.log in the take folder.' >&2
    exit 1
fi
touch "$work/fresh"
owned=1
if ! QVM_MAX=11 "$qvm" up "$machine" --sound >"$take/boot.log" 2>&1; then
    if grep -q 'is already up' "$take/boot.log"; then owned=0; fi
    echo 'See boot.log in the take folder.' >&2
    exit 1
fi

"$qvm" put "$machine" "$sound_driver" "$sound_setup" /tmp/
"$qvm" sudo "$machine" '
    set -e
    for pid in $(pidin -f an | awk "\$2 ~ /(^|\\/)io-snd\$/ && \$1 ~ /^[0-9]+\$/ {print \$1}"); do
        kill -TERM "$pid"
    done
    cp /tmp/sndrv-ctrl-virtio_snd.so /usr/lib/
    chmod 755 /usr/lib/sndrv-ctrl-virtio_snd.so
'
QVM_TIMEOUT=30 "$qvm" sudo "$machine" 'io-snd -c /tmp/io_snd_virtio.conf </dev/null >/tmp/vsnd-start.log 2>&1 & waitfor /dev/snd/controlC0 15'
"$qvm" sudo "$machine" 'mkdir -p /tmp/stillwatch'
cp film/guest.sh "$work/demo.sh"
"$qvm" ssh "$machine" 'umask 077 && mkdir /tmp/stillwatch-film /tmp/stillwatch-film/audio'
"$qvm" put "$machine" "$work"/parts/sw-{camera,guard,local,notify} "$work/demo.sh" \
    film/{guest.py,fixture.py,player.sh,film-reports.csv,film-filler.csv} film/pictures/*.jpg src/common/sw_msgs.py src/voice/sw-voice \
    src/web/*.{py,html,js,css} src/notify/tests/smtp.py tests/target/t6-relay.py \
    /tmp/stillwatch-film/
"$qvm" put "$machine" src/voice/audio/{,recorded-}question[1-4].wav /tmp/stillwatch-film/audio/
if [[ -n "$reply" ]]; then
    QVM_TIMEOUT=240 "$qvm" sudo "$machine" 'apk add whisper.cpp' >"$take/voice-setup.log" 2>&1
    "$qvm" put "$machine" "$work/spoken-reply.wav" "$work/ggml-tiny.en.bin" /tmp/stillwatch-film/
fi
"$qvm" ssh "$machine" 'cd /tmp/stillwatch-film && chmod 700 sw-camera sw-guard sw-local sw-notify player.sh'
"$qvm" sudo "$machine" 'sh /tmp/stillwatch-film/demo.sh web'
port=$("$qvm" info "$machine" | sed -n 's/^ssh_port=\([0-9]*\).*/\1/p')
[[ "$port" =~ ^[0-9]+$ ]]
"$runner" -B film/session.py "$port" "$take" "$browser"
"$qvm" sudo "$machine" sync
capture=$("$qvm" info "$machine" | sed -n 's/^dir=//p')/out.wav
stop_machine
[[ -s "$capture" && "$capture" -nt "$work/fresh" ]] || { echo 'The guest WAV is missing.' >&2; exit 1; }
cp -- "$capture" "$take/guest.wav"
PYTHONPATH=film python3 -B - "$take" <<'PY'
from pathlib import Path
import sys

from timeline import load

take = Path(sys.argv[1])
load(take / "terminal.json", take / "captions.srt")
PY
printf 'Saved the live product take to %s\n' "$take"
