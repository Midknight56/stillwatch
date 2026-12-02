#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
cd "$(dirname "$0")/../.."
python3 -B src/voice/tests/test_voice.py

machine=${SW_TEST_MACHINE:-l2-sol-f-1}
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
cleanup() {
    if (( guest_started )); then qvm down "$machine"; fi
    rm -rf -- "$work"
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

guest_started=1
qvm up "$machine" --cpus 4 --mem 4G --sound >/dev/null
qvm sudo "$machine" 'apk add whisper.cpp' >/dev/null
qvm put "$machine" "$sound/x86_64/sndrv-ctrl-virtio_snd.so" "$sound/io_snd_virtio.conf" /tmp/
qvm sudo "$machine" 'slay -f io-snd 2>/dev/null; cp /tmp/sndrv-ctrl-virtio_snd.so /usr/lib/ && chmod 755 /usr/lib/sndrv-ctrl-virtio_snd.so'
qvm sudo "$machine" 'io-snd -c /tmp/io_snd_virtio.conf </dev/null >/tmp/vsnd-start.log 2>&1'
qvm sudo "$machine" 'waitfor /dev/snd/controlC0 5'

qvm ssh "$machine" 'mkdir -m 700 sw-t4 && mkdir sw-t4/audio sw-t4/clips'
qvm put "$machine" "$work/sw-voice" "$work/device" "$suite/guest.py" \
    "$work/ggml-tiny.en.bin" src/common/sw_msgs.py "$c4/sentences.csv" sw-t4/
qvm put "$machine" "$voice"/audio/question[1-4].wav sw-t4/audio/
qvm put "$machine" "$work"/{f,h}[0-9][0-9].wav "$work"/{n,s}0[12].wav sw-t4/clips/
qvm ssh "$machine" 'chmod 700 sw-t4/sw-voice sw-t4/device'
QVM_TIMEOUT=500 qvm sudo "$machine" 'cd sw-t4 && python3 -B guest.py'
qvm sudo "$machine" sync
qvm down "$machine"

capture=${QVM_STATE:-$HOME/qvm}/$machine/out.wav
sox "$capture" -r 16000 -c 1 -b 16 "$work/question-check.wav" \
    silence 1 0.04 1% reverse silence 1 0.04 1% reverse pad 0.1 0.1
qvm up "$machine" --cpus 4 --mem 4G --keep >/dev/null
qvm put "$machine" "$work/question-check.wav" sw-t4/
qvm ssh "$machine" 'cd sw-t4 && whisper-cli -m ggml-tiny.en.bin -f question-check.wav -t 4 -l en -ng -otxt -of question-check >/dev/null 2>&1'
qvm get "$machine" sw-t4/question-check.txt "$work/"
python3 -B "$suite/check_capture.py" "$work/question-check.txt"
qvm down "$machine"
guest_started=0
if systemctl is-active --quiet "qvm-$machine"; then exit 1; fi
echo 'PASS test machine is down'
