#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
target=${1:?Usage: fetch-model.sh /path/to/ggml-tiny.en.bin}
digest=921e4cf8686fdd993dcd081a5da5b6c365bfde1162e72b08d75ac75289920b1f
verify() { printf '%s  %s\n' "$digest" "$1" | sha256sum --check --status; }
if verify "$target" 2>/dev/null; then exit 0; fi
pending=$(mktemp "${target}.XXXXXXXX")
trap 'rm -f -- "$pending"' EXIT
curl -fsSL --retry 2 --max-time 180 -o "$pending" \
    https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny.en.bin
verify "$pending" || { echo 'Voice model checksum did not match' >&2; exit 1; }
mv -f -- "$pending" "$target"
