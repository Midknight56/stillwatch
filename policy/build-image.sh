#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -eo pipefail
source ~/qnx800/qnxsdp-env.sh >/dev/null
set -u

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/.." && pwd)
base=$(realpath "${1:?usage: build-image.sh BASE_POLICY WSL_OUTPUT SSH_PUBLIC_KEY}")
output=$(realpath -m "${2:?WSL output directory required}")
key=$(realpath "${3:?SSH public key required}")
case "$output/" in /mnt/*|/|/tmp/) echo 'Use a dedicated WSL build directory' >&2; exit 2 ;; esac
case "$output/" in "$repo/"*) echo 'Keep the image outside Git' >&2; exit 2 ;; esac
mkdir -p "$output"
cd "$output"

# Preserve the base system roles while limiting the appended app roles.
awk '
    /^ability network\/jailroot allow \{ root nonroot \};$/ {
        print "ability network/jailroot;";
        found = 1;
        next;
    }
    /^type [a-zA-Z0-9_]+;$/ {
        type = $2;
        sub(/;$/, "", type);
        if (type != "default" && type != "default_rules")
            roles[++count] = type;
    }
    {print}
    END {
        if (!found || !count) {
            print "Base policy is missing the network ability or system role declarations" > "/dev/stderr";
            exit 1;
        }
        for (i = 1; i <= count; i++)
            print "allow " roles[i] " self:ability { nonroot network/jailroot };";
    }
' "$base" >stillwatch.policy
cat "$here/roles.policy" >>stillwatch.policy
secpolcompile -o stillwatch.secpol stillwatch.policy
mkqnximage --build --force --noprompt --type=qemu --boot-mode=qemu --graphics=no \
    --python=yes --slm=yes --secpol=secure --policy="$output/stillwatch.policy" --ssh-ident="$key"
