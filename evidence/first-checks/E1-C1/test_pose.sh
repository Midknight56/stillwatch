#!/bin/sh
set -eu

model=$1
size=$2
cd "$(dirname "$0")"
if [ ! -f pose_probe.py ]; then
    echo "FAIL: pose probe script is missing"
    exit 1
fi

if ! result=$(python3 pose_probe.py "$model" "$size" "frames-$size.rgb"); then
    echo "FAIL: pose probe did not complete for $model at $size"
    exit 1
fi
printf '%s\n' "$result"
printf '%s\n' "$result" | awk '
    $1 == "POSE" && $4 == "frames=100" && $5 ~ /^bodies=[1-9][0-9]*$/ {
        split($5, bodies, "=")
        split($6, fps, "=")
        if (bodies[2] <= 100 && fps[2] + 0 >= 5) pass = 1
    }
    END {
        if (pass) { print "PASS: body found and at least 5 frames per second"; exit 0 }
        print "FAIL: need 100 frames, a body, and at least 5 frames per second"
        exit 1
    }
'
