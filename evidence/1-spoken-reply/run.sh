#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -eo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
reply=${1:?Pass the existing T4 f02 WAV}
model=${2:?Pass the downloaded tiny English model}
proof=evidence/1-spoken-reply
machine=stillwatch-g16
qvm=tools/qvm
sound=${SW_VOICE_SOUND_DIR:-/mnt/d/Projects/qnx-entries/_shared/sound}
browser=${SW_TEST_CHROME:-$HOME/.cache/qnx-browser/chrome-headless-shell-linux64/chrome-headless-shell}
runner=${SW_TEST_PYTHON:-$HOME/.venvs/sw-t7/bin/python}
source "$HOME/qnx800/qnxsdp-env.sh" >/dev/null
set -u
umask 077
work=$(mktemp -d)
owned=0
active() {
    "$qvm" list | awk -v name="$machine" '$1 == name && $2 == "active" {found=1} END {exit !found}'
}
cleanup() {
    local result=$?
    if (( owned )); then
        if "$qvm" down "$machine" >/dev/null && ! active; then
            echo "PASS The proof machine is down."
        else
            echo "Could not confirm the proof machine is down." >&2
            result=1
        fi
    fi
    rm -rf -- "$work"
    exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
exec 8>"/tmp/stillwatch-spoken-$machine.lock"
flock -n 8
exec 9>/tmp/qnx-browser.lock
flock -n 9
if active || pgrep -f '[c]hrome-headless-shell' >/dev/null; then
    echo 'The reply check needs an unused machine and a free browser slot.' >&2
    exit 1
fi
free_kb=$(powershell.exe -NoProfile -NonInteractive -Command '(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory' | tr -d '\r')
[[ "$free_kb" =~ ^[0-9]+$ ]] && (( free_kb >= 16 * 1024 * 1024 )) ||
    { echo 'The reply check needs 16 GB of free Windows memory.' >&2; exit 1; }
cp -- "$reply" "$work/spoken-reply.wav"
cp -- "$model" "$work/ggml-tiny.en.bin"
printf 'Reply SHA256: '
sha256sum "$work/spoken-reply.wav" | cut -d ' ' -f 1
bash src/voice/fetch-model.sh "$work/ggml-tiny.en.bin"
make -s TARGET="$work" "$work/sw-guard" "$work/sw-local"
if (( $("$qvm" list | awk '$2 == "active" {count++} END {print count + 0}') > 10 )); then
    echo 'The reply check needs ten or fewer active machines.' >&2
    exit 1
fi
owned=1
if ! boot=$(QVM_MAX=11 QVM_MINFREE_MB=16384 "$qvm" up "$machine" --cpus 4 --mem 4G --sound 2>&1); then
    if [[ "$boot" == *'already up'* ]]; then owned=0; fi
    printf '%s\n' "$boot" | sed -E 's/ \([0-9]+ s\)//' >&2
    exit 1
fi
QVM_TIMEOUT=240 "$qvm" sudo "$machine" 'apk add whisper.cpp' >"$work/packages.log" 2>&1 ||
    { cat "$work/packages.log"; exit 1; }
"$qvm" put "$machine" "$sound/x86_64/sndrv-ctrl-virtio_snd.so" "$sound/io_snd_virtio.conf" /tmp/
"$qvm" sudo "$machine" '
    set -e
    for pid in $(pidin -f an | awk "\$2 ~ /(^|\\/)io-snd\$/ && \$1 ~ /^[0-9]+\$/ {print \$1}"); do
        kill -TERM "$pid"
    done
    cp /tmp/sndrv-ctrl-virtio_snd.so /usr/lib/
    chmod 755 /usr/lib/sndrv-ctrl-virtio_snd.so
'
QVM_TIMEOUT=30 "$qvm" sudo "$machine" 'io-snd -c /tmp/io_snd_virtio.conf </dev/null >/tmp/vsnd-start.log 2>&1 & waitfor /dev/snd/controlC0 15'
"$qvm" ssh "$machine" 'umask 077 && mkdir /tmp/stillwatch-film /tmp/stillwatch-film/audio'
"$qvm" put "$machine" "$work"/{sw-guard,sw-local,spoken-reply.wav,ggml-tiny.en.bin} \
    film/{guest.py,fixture.py,player.sh} "$proof/guest-proof.py" src/common/sw_msgs.py src/voice/sw-voice \
    src/web/*.{py,html,js,css} /tmp/stillwatch-film/
"$qvm" put "$machine" src/voice/audio/{,recorded-}question[1-4].wav /tmp/stillwatch-film/audio/
"$qvm" ssh "$machine" 'cd /tmp/stillwatch-film && chmod 700 sw-guard sw-local player.sh'
QVM_TIMEOUT=200 "$qvm" sudo "$machine" 'cd /tmp/stillwatch-film && python3 -Bu guest-proof.py' >"$work/probe.log" 2>&1 &
remote=$!
port=$("$qvm" info "$machine" | sed -n 's/^ssh_port=\([0-9]*\).*/\1/p')
result=0
"$runner" -B "$proof/page-proof.py" "$machine" "$port" "$browser" || result=$?
if (( result )) && kill -0 "$remote" 2>/dev/null; then kill "$remote"; fi
wait "$remote" || result=1
cat "$work/probe.log"
if (( result )); then
    "$qvm" sudo "$machine" 'cd /tmp/stillwatch-film && for f in guard.log voice.out web.out; do if test -f "$f"; then cat "$f"; fi; done'
fi
exit "$result"
