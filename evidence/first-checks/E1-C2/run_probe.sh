#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"

mode=${1:?use local or guest}
seconds=${2:-60}
machine=stillwatch-g2-1
case "$mode" in
    local) host=127.0.0.1 ;;
    guest) host=10.0.2.2 ;;
    *) echo 'use local or guest' >&2; exit 2 ;;
esac

scratch=$(mktemp -d /tmp/stillwatch-E1-C2.XXXXXXXX)
server_pid=
boot_attempted=
cleanup() {
    if [[ -n "$server_pid" ]]; then
        kill "$server_pid" 2>/dev/null || true
        wait "$server_pid" 2>/dev/null || true
    fi
    rm -rf -- "$scratch"
    if [[ -n "$boot_attempted" ]] && qvm info "$machine" >/dev/null 2>&1; then
        qvm down "$machine"
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ "$mode" == guest ]]; then
    boot_attempted=1
    for ((attempt=1; attempt<=24; attempt++)); do
        if boot=$(qvm up "$machine" 2>&1); then
            printf '%s up\n' "$machine"
            break
        fi
        if [[ "$boot" != *"limit reached:"* || "$attempt" == 24 ]]; then
            printf '%s\n' "$boot" >&2
            exit 1
        fi
        if [[ "$attempt" == 1 ]]; then
            printf '%s\n' "$boot" >&2
        fi
        sleep 10
    done
    qvm ssh "$machine" python3 --version
    qvm put "$machine" camera_reader.py /tmp/
fi

status=0
for size in 640x480 1280x720; do
    python3 make_frames.py "$scratch/$size" "${size%x*}" "${size#*x}"
    for rate in 10 15; do
        printf '\ncase=%s target_fps=%s seconds=%s reader=%s\n' "$size" "$rate" "$seconds" "$mode"
        server_log="$scratch/server-$size-$rate.log"
        python3 camera_server.py "$scratch/$size" "$rate" --seconds "$seconds" >"$server_log" 2>&1 &
        server_pid=$!
        for ((attempt=1; attempt<=100; attempt++)); do
            [[ -s "$server_log" ]] && break
            kill -0 "$server_pid"
            sleep 0.05
        done
        IFS= read -r ready < "$server_log"
        printf '%s\n' "$ready"
        port=${ready%% *}
        [[ "$port" == port=* ]]
        base="http://$host:${port#port=}"
        if [[ "$mode" == guest ]]; then
            qvm ssh "$machine" curl -fsS --max-time 5 "$base/health"
            reader=(qvm ssh "$machine" python3 /tmp/camera_reader.py)
        else
            curl -fsS --max-time 5 "$base/health"
            reader=(python3 camera_reader.py)
        fi
        timeout "$((seconds + 20))" "${reader[@]}" "$base/stream" "$rate" --seconds "$seconds" || status=1
        kill "$server_pid"
        wait "$server_pid" 2>/dev/null || true
        server_pid=
    done
done
exit "$status"
