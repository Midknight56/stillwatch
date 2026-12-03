#!/usr/bin/env bash
set -euo pipefail
mode=$1
model=$2
videos=$3
labels=$4
output=$5
references=${6:-}
guest=stillwatch-g4-1
remote=/tmp/e1-c5b
here=$(dirname "$0")

mkdir -p "$output"
python3 - "$labels" "$output/manifest.json" <<'PY'
import json
from pathlib import Path
import sys

labels, destination = map(Path, sys.argv[1:])
index = json.loads((labels / "index.json").read_text())
manifest = []
for clip in index["clips"]:
    meta = json.loads((labels / clip["labels"]).read_text())
    manifest.append(dict(name=clip["name"], lighting=clip["lighting"], labels=clip["labels"],
                         size=[meta["width"], meta["height"]], count=meta["frame_count"]))
destination.write_text(json.dumps(manifest))
PY

qvm ssh "$guest" mkdir -p "$remote"
qvm put "$guest" "$output/manifest.json" "$here/pose_probe.py" "$here/pose_trials.py" \
    "$here/crops.py" "$here/frames.py" "$videos"/*.avi "$remote"
if [[ $mode == labels ]]; then
    qvm put "$guest" "$labels"/*.labels.json "$remote"
elif [[ $mode == background ]]; then
    qvm put "$guest" "$references"/day.jpg "$references"/evening.jpg "$remote"
fi
qvm ssh "$guest" python3 "$remote/pose_trials.py" "$mode" "$model" "$remote" "$remote/points.tar.gz" \
    2> "$output/probe.stderr" | tee "$output/probe.log"
qvm get "$guest" "$remote/points.tar.gz" "$output"
tar -xzf "$output/points.tar.gz" -C "$output"
