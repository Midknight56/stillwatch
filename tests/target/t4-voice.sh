#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"
python3 -B src/voice/tests/test_voice.py

machine=${SW_TEST_MACHINE:-stillwatch-g6-1}
[[ "$machine" =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]] || exit 2
exec 9>"/tmp/stillwatch-t4-${machine}.lock"
flock -n 9 || { echo 'T4 machine is in use'; exit 1; }
if systemctl is-active --quiet "qvm-$machine"; then
    echo "T4 needs a fresh test machine: $machine is already active"; exit 1
fi
source "$HOME/qnx800/qnxsdp-env.sh" >/dev/null

voice=src/voice
suite=$voice/tests
c4=evidence/first-checks/E1-C4
sound=${SW_VOICE_SOUND_DIR:-/mnt/d/Projects/qnx-entries/_shared/sound}
work=$(mktemp -d /tmp/stillwatch-t4.XXXXXXXX)
guest_started=0
stage=fixtures
cleanup() {
    local result=$?
    if (( result )); then printf 'FAIL T4 %s exited %s\n' "$stage" "$result" >&2; fi
    if (( guest_started )); then "$root/tools/qvm" down "$machine" || result=1; fi
    rm -rf -- "$work"
    exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

if [[ -n ${SW_VOICE_FIXTURES:-} ]]; then
    cp "$SW_VOICE_FIXTURES"/{f,h}[0-9][0-9].wav "$SW_VOICE_FIXTURES"/{n,s}0[12].wav "$work/"
else
    powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass \
        -File "$(wslpath -w "$PWD/$c4/windows-voices.ps1")" -OutputDir "$(wslpath -w "$work")"
    python3 -B -W ignore::DeprecationWarning "$c4/generate.py" "$work"
fi
model=${SW_VOICE_MODEL:-$work/ggml-tiny.en.bin}
bash "$voice/fetch-model.sh" "$model"
if [[ "$model" != "$work/ggml-tiny.en.bin" ]]; then
    cp "$model" "$work/ggml-tiny.en.bin"
fi
cp "$voice/sw-voice" "$work/sw-voice"
chmod 700 "$work/sw-voice"
qcc -Vgcc_ntox86_64 -std=c11 -Wall -Wextra -Werror -D_QNX_SOURCE -Iinclude \
    "$suite/device.c" -o "$work/device"

boot() {
    local output
    while true; do
        guest_started=1
        if output=$("$root/tools/qvm" up "$machine" --cpus 4 --mem 4G "$@" 2>&1); then return 0; fi
        case "$output" in
            *'limit reached:'*|*'free in WSL'*|*'the Windows PC has only '*)
                guest_started=0
                echo 'Waiting for a T4 test machine slot'
                sleep 60
                ;;
            *)
                if [[ "$output" == *'already up'* ]]; then guest_started=0; fi
                printf '%s\n' "$output" >&2
                return 1
                ;;
        esac
    done
}

stage='recording guest setup'
boot --sound
QVM_TIMEOUT=240 "$root/tools/qvm" sudo "$machine" 'apk add whisper.cpp' >/dev/null
"$root/tools/qvm" put "$machine" "$sound/x86_64/sndrv-ctrl-virtio_snd.so" "$sound/io_snd_virtio.conf" /tmp/
"$root/tools/qvm" sudo "$machine" 'slay -f io-snd 2>/dev/null; cp /tmp/sndrv-ctrl-virtio_snd.so /usr/lib/ && chmod 755 /usr/lib/sndrv-ctrl-virtio_snd.so'
stage='file audio setup'
QVM_TIMEOUT=30 "$root/tools/qvm" sudo "$machine" 'io-snd -c /tmp/io_snd_virtio.conf </dev/null >/tmp/vsnd-start.log 2>&1 &
    waitfor /dev/snd/controlC0 15 || { cat /tmp/vsnd-start.log; exit 1; }'

"$root/tools/qvm" ssh "$machine" 'mkdir -m 700 sw-t4 && mkdir sw-t4/audio sw-t4/clips'
"$root/tools/qvm" put "$machine" "$work/sw-voice" "$work/device" "$suite/guest.py" \
    "$work/ggml-tiny.en.bin" src/common/sw_msgs.py "$c4/sentences.csv" sw-t4/
"$root/tools/qvm" put "$machine" "$voice"/audio/{,recorded-}question[1-4].wav sw-t4/audio/
"$root/tools/qvm" put "$machine" "$work"/{f,h}[0-9][0-9].wav "$work"/{n,s}0[12].wav sw-t4/clips/
"$root/tools/qvm" ssh "$machine" 'chmod 700 sw-t4/sw-voice sw-t4/device'
stage='voice replies and recording'
QVM_TIMEOUT=500 "$root/tools/qvm" sudo "$machine" 'cd sw-t4 && python3 -B guest.py'
"$root/tools/qvm" sudo "$machine" sync
"$root/tools/qvm" down "$machine"
guest_started=0

capture=${QVM_STATE:-$HOME/qvm}/$machine/out.wav
sox "$capture" -r 16000 -c 1 -b 16 "$work/question-check.wav" \
    silence 1 0.04 1% reverse silence 1 0.04 1% reverse pad 0.1 0.1
stage='recording check'
boot --keep
"$root/tools/qvm" put "$machine" "$work/question-check.wav" sw-t4/
"$root/tools/qvm" ssh "$machine" 'cd sw-t4 && whisper-cli -m ggml-tiny.en.bin -f question-check.wav -t 4 -l en -ng -otxt -of question-check >/dev/null 2>&1'
"$root/tools/qvm" get "$machine" sw-t4/question-check.txt "$work/"
python3 -B "$suite/check_capture.py" "$work/question-check.txt"
python3 -B "$suite/check_voice.py" "$work/question-check.wav" "$voice/audio"
"$root/tools/qvm" down "$machine"
guest_started=0
if systemctl is-active --quiet "qvm-$machine"; then exit 1; fi
echo 'PASS test machine is down'
