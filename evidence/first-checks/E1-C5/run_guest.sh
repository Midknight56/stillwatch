#!/usr/bin/env bash
set -euo pipefail

scratch=$1
manifest=${2:-"$scratch/frames.log"}
guest=stillwatch-g4-1
remote=/tmp/e1-c5
here=$(dirname "$0")

qvm put "$guest" "$here/pose_probe.py" "$remote"
while read -r clip expected size fps; do
    gzip -1c "$scratch/$clip.rgb" > "$scratch/$clip.rgb.gz"
    qvm put "$guest" "$scratch/$clip.rgb.gz" "$remote"
    output=$(qvm ssh "$guest" python3 "$remote/pose_probe.py" full "$size" \
        "$remote/$clip.rgb.gz" "$remote/$clip.json" 2> "$scratch/$clip.stderr")
    [[ $output == "POSE frames=$expected bodies="* ]]
    printf '%s %s\n' "$clip" "$output"
    qvm get "$guest" "$remote/$clip.json" "$scratch"
    qvm ssh "$guest" rm "$remote/$clip.rgb.gz"
done < "$manifest"
