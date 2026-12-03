#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
#
# Collect the base security policy for the secure T6 test.
# It builds an open image, boots it once and saves the rules the running guest reports.
# Output: build/policy/base.policy (kept, so later gates reuse it). Pass --fresh to collect again.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
out=$root/build/policy
fresh=0
[[ ${1:-} == --fresh ]] && fresh=1
if (( ! fresh )) && [[ -s $out/base.policy ]]; then
    echo "base policy present: $out/base.policy ($(stat -c %s "$out/base.policy") bytes)"
    exit 0
fi
command -v mkqnximage >/dev/null || { echo 'Load the kit environment first: source ~/qnx800/qnxsdp-env.sh'; exit 2; }
rm -rf "$out"
mkdir -p "$out/open"
# ssh refuses a private key that others can read, and a clone on a Windows drive cannot
# hold private file modes, so the key lives in a private folder outside the checkout.
keys=$(mktemp -d)
chmod 700 "$keys"
ssh-keygen -q -t ed25519 -N '' -f "$keys/guest-key"
cp "$keys/guest-key.pub" "$out/guest-key.pub"
(
    cd "$out/open"
    mkqnximage --noprompt --type=qemu --boot-mode=qemu --graphics=no \
        --python=yes --slm=yes --secpol=open --ssh-ident="$out/guest-key.pub"
) >"$out/mkqnximage.log" 2>&1 || { echo "Open image build failed; see $out/mkqnximage.log"; exit 1; }
machine=${SW_POLICY_MACHINE:-stillwatch-g$$}
trap '"$root/tools/qvm" down "$machine" >/dev/null 2>&1 || true; rm -rf "$keys"' EXIT
until error=$(QVM_IMG="$out/open/output" "$root/tools/qvm" up "$machine" 2>&1 >/dev/null); do
    case $error in
        *"limit reached:"*) echo 'waiting for a test machine slot'; sleep 60 ;;
        *) printf '%s\n' "$error" >&2; exit 1 ;;
    esac
done
port=$("$root/tools/qvm" info "$machine" | sed -n 's/^ssh_port=\([0-9]*\).*/\1/p')
ssh -n -i "$keys/guest-key" -o BatchMode=yes -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -p "$port" \
    root@127.0.0.1 cat /dev/secpolgenerate/policy >"$out/base.policy.part"
test -s "$out/base.policy.part"
mv "$out/base.policy.part" "$out/base.policy"
echo "base policy collected: $out/base.policy ($(stat -c %s "$out/base.policy") bytes)"
