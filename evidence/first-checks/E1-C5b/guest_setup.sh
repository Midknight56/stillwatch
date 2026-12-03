#!/usr/bin/env bash
set -eo pipefail
guest=stillwatch-g4-1
scratch=$1
mkdir -p "$scratch"
source ~/qnx800/qnxsdp-env.sh

while ! qvm up "$guest" --cpus 4 --mem 4G > "$scratch/qvm-up.log" 2>&1; do
    cat "$scratch/qvm-up.log"
    if ! grep -q 'limit reached: 10 machines' "$scratch/qvm-up.log"; then
        exit 1
    fi
    sleep 60
done
printf 'guest=%s cpus=4 memory=4G\n' "$guest"
qvm sudo "$guest" apk add python3-mediapipe-cpu
qvm ssh "$guest" mkdir -p /tmp/e1-c5b
qvm sudo "$guest" apk list --installed | grep -E 'python3-(mediapipe|pillow|numpy)'
qvm ssh "$guest" ls -l /usr/lib/python3.14/site-packages/mediapipe/modules/pose_landmark
qvm ssh "$guest" ls -l /usr/lib/python3.14/site-packages/mediapipe/modules/pose_detection
