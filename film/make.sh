#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
output=/mnt/d/Projects/qnx-entries/_data/stillwatch/film

usage() {
    printf '%s\n' 'Usage: bash film/make.sh record stillwatch-g<N> TAKE | render TAKE | check TAKE | test' >&2
    exit 2
}

case "${1:-}:$#" in
    test:1)
        bash -n film/make.sh
        bash -n film/record.sh
        sh -n film/guest.sh
        sh -n film/player.sh
        python3 -B -c 'from pathlib import Path; [compile(path.read_bytes(), str(path), "exec") for path in Path("film").glob("*.py")]'
        exec python3 -B -m unittest discover -s film -v
        ;;
    record:3|render:2|check:2)
        mode=$1
        take=${!#}
        [[ "$take" =~ ^[a-zA-Z0-9][a-zA-Z0-9_-]{0,49}$ ]] || usage
        take="$output/$take"
        if [[ "$mode" == record ]]; then
            [[ "$2" =~ ^stillwatch-g[0-9]{1,19}$ ]] || usage
            exec bash film/record.sh "$2" "$take"
        fi
        exec python3 -B "film/$mode.py" "$take/terminal.json" "$take/captions.srt" "$take"
        ;;
    *) usage ;;
esac
