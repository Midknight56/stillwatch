#!/bin/sh
set -eu
cd /tmp

if [ "${1:-}" != check ]; then
    mkdir -m 755 /tmp/c3-policy
    cp secpol.bin /tmp/c3-policy/secpol.bin
    chmod 444 /tmp/c3-policy/secpol.bin
    ln -sP /tmp/c3-policy/secpol.bin /proc/boot/secpol.bin
    secpol -v
    secpolpush
fi
secpol -Q
sysctl qnx.sec.jail_types
./launch_probe transition

check=0
output=$(sh ./check-policy.sh /tmp/socket_probe typed 2>&1) || check=$?
printf '%s\n' "$output"
[ "$check" -eq 0 ] || exit "$check"

vision_pid=$(printf '%s\n' "$output" | sed -n 's/^probe: pid=\([0-9][0-9]*\) euid=.*/\1/p' | tail -1)
[ -n "$vision_pid" ] || exit 1
denial=$(slog2info | grep 'io_sock\.' | grep -F "check_ability: client pid=$vision_pid rejected for ability=network/jailroot")
printf '%s\n' "$denial" | sed 's/^.*\(io_sock\.\)/\1/'
echo 'PASS: system log matched the vision process'
