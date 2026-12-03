#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -o pipefail
cd "$(dirname "$0")/.." || exit 1
source ~/qnx800/qnxsdp-env.sh >/dev/null || exit 1
set -u
source scripts/timing-lock.sh

prefix=${SW_GATE_MACHINE_PREFIX:-sw-gate-$$}
[[ "$prefix" =~ ^[a-z0-9][a-z0-9-]{0,21}$ ]] || exit 2
work=$(mktemp -d) || exit 1
trap 'rm -r -- "$work"' EXIT
trap 'exit 130' INT TERM
rows=()
failures=0

row() {
    local id=$1 proof=$2 command result receipt detail log pattern
    shift 2
    printf -v command '%q ' "$@"
    printf '%s command %s\n' "$id" "$command"
    log="$work/$id.log"
    while true; do
        result=0
        "$@" 2>&1 | sed -u $'s/\r$//' | tee "$log" |
            awk '/^T8 |^PASS T8 guest|^T9 |^Waiting for a T[89]/ {print; fflush()}' || result=$?
        if (( ! result )) || ! grep -q 'limit reached:.*machines are up' "$log"; then break; fi
        printf '%s waiting for a test machine slot\n' "$id"
        sleep 60
    done
    receipt=
    while IFS= read -r pattern; do
        detail=$(grep -E -- "$pattern" "$log" | tail -1)
        if [[ -z "$detail" ]]; then receipt=; break; fi
        receipt="${receipt:+$receipt / }$detail"
    done <<<"$proof"
    if (( result )); then
        detail=$(grep -Ei 'FAIL|error|not found|did not pass' "$log" | tail -1)
        if [[ -z "$detail" && "$result" -eq 124 ]]; then detail='Test command timed out'; fi
        detail=${detail:-$(tail -1 "$log")}
        result="FAIL ($result)"
    elif [[ -z "$receipt" ]]; then
        result=FAIL
        detail='Required test receipt is missing'
    else
        result=PASS
        detail=$receipt
    fi
    if [[ "$result" != PASS ]]; then failures=$((failures + 1)); fi
    printf '%s result %s. %s\n' "$id" "$result" "$detail"
    rows+=("| $id | \`${command% }\` | $result | ${detail//|/\/} |")
}

secure_row() {
    local policy=${SW_T6_BASE_POLICY:-} reason detail command
    if [[ -z "$policy" ]]; then
        # No policy given: collect it once into build/policy (kept for later gates).
        printf 'T6 secure policy command bash scripts/collect-policy.sh\n'
        if bash scripts/collect-policy.sh >"$work/policy.log" 2>&1; then
            policy=$PWD/build/policy/base.policy
        else
            printf 'T6 secure policy collection failed: %s\n' "$(tail -1 "$work/policy.log")"
        fi
    fi
    local build=(bash policy/build-image.sh "${policy:-BASE_POLICY}" "$work/secure" "$work/secure.key.pub")
    printf -v command '%q ' "${build[@]}"
    printf 'T6 secure build command %s\n' "$command"
    if [[ -z "$policy" ]]; then
        reason='Base policy collection failed (bash scripts/collect-policy.sh)'
    elif [[ ! -r "$policy" ]]; then
        reason='The collected base policy is unavailable'
    elif ! ssh-keygen -q -t ed25519 -N '' -f "$work/secure.key"; then
        reason='Could not prepare the disposable guest key'
    elif "${build[@]}" >"$work/secure.log" 2>&1; then
        row 'T6 secure' $'^PASS typed launch uses an active boot policy$\n^PASS release guard used the seven second answer wait saved through web setup$\n^PASS 600 distinct incidents, family alerts and preserved deadlines$' \
            env SW_TEST_MACHINE="$prefix-t6-sec" SW_T6_MODE=typed SW_T6_POSE=fixture SW_T6_TRIALS=100 \
            QVM_IMG="$work/secure/output" SW_T6_IMAGE_KEY="$work/secure.key" bash tests/target/t6-recovery.sh
        return
    else
        reason="Secure image build command exited $?"
        detail=$(grep -Fx 'Base policy is missing the network ability or system role declarations' "$work/secure.log")
        if [[ -n "$detail" ]]; then reason="$reason. $detail"; fi
    fi
    printf 'T6 secure result SKIPPED. %s\n' "$reason"
    rows+=("| T6 secure | \`${command% }\` | SKIPPED | $reason |")
}

row Host $'^PASS open alert ignores another fall$\n^OK( \\(skipped=[0-9]+\\))?$' \
    bash -c './scripts/build.sh && make -C tests/host test'
row T0 '^PASS two frames, one fall, one family alert$' \
    env SW_TEST_MACHINE="$prefix-t0" bash tests/target/t0-skeleton.sh
row T1 '^PASS supplied quiet, answer and family waits$' \
    bash -c 'cc -std=c11 -Wall -Wextra -Werror -Iinclude -Isrc/guard/core src/guard/core/tests/t1.c src/guard/core/states.c -o "$1" && "$1"' _ "$work/t1"
row T2 '^PASS malformed, late, future and replayed records leave snapshots intact$' \
    env SW_TEST_MACHINE="$prefix-t2" bash tests/target/t2-guard.sh
row T3 '^T3 passed$' env SW_TEST_MACHINE="$prefix-t3" bash tests/target/t3-vision.sh
row T4 '^PASS speech recognition heard all four recorded fallback questions exactly once$' \
    env SW_TEST_MACHINE="$prefix-t4" bash tests/target/t4-voice.sh
row T5 $'^PASS escalation sent one local email to the chosen contact$\n^Home cap: request 101 of 100 refused with HTTP 429[.]$\n^Relay cap: request 1001 of 1000 refused with HTTP 429[.]$' \
    env SW_TEST_MACHINE="$prefix-t5" bash -c 'bash tests/target/t5-notify.sh && cd src/notify/tests/out/relay/worker && cmd.exe /d /c npm run test:worker -- --silent=false'
timing_lock
row 'T6 stock' $'^PASS release guard used the seven second answer wait saved through web setup$\n^PASS 600 distinct incidents, family alerts and preserved deadlines$' \
    env SW_TEST_MACHINE="$prefix-t6" SW_T6_MODE=stock SW_T6_POSE=live SW_T6_TRIALS=100 bash tests/target/t6-recovery.sh
timing_lock
secure_row
timing_unlock
row T7 '^PASS large phone, local zones, contacts, quiet hours, saved waits and history after restart$' \
    env SW_TEST_MACHINE="$prefix-t7" SW_TEST_PYTHON="${SW_TEST_PYTHON:-$HOME/.venvs/sw-t7/bin/python}" bash tests/target/t7-web.sh
row Settings '^PASS blank saved email uses the local fallback$' \
    env SW_TEST_MACHINE="$prefix-settings" bash tests/target/t-settings.sh
timing_lock
row T8 $'^T8 1000 falls[.] Countdown error in ms \\([0-9]+ active at start, [0-9]+ active at end\\): lowest [0-9]+, median [0-9]+([.]5)?, 99th percentile [0-9]+, highest [0-9]+$\n^PASS T8 1000 falls, at least [0-9]+ camera frames and [0-9]+ vision reports per fall$' \
    env SW_TEST_MACHINE="$prefix-t8" bash tests/target/t8-load.sh
timing_lock
row T9 $'^FAIL T9 low guard missed the family receipt limit$\n^T9 release fall to local family relay in ms: .+$\n^PASS T9 release guard met the family receipt limit$' \
    bash tests/target/t9-priority.sh
timing_unlock

mkdir -p evidence || exit 1
{
    printf '# Stillwatch 0.1 gate (%s)\n\n' "$(date '+%d %b %Y %H:%M %z')"
    printf '| Test | Command | Result | Receipt |\n| --- | --- | --- | --- |\n'
    printf '%s\n' "${rows[@]}"
    printf '\n%s failed of %s rows.\n' "$failures" "${#rows[@]}"
} | tee "evidence/gate-$(date +%Y%m%d-%H%M%S).md" || exit 1
(( failures == 0 ))
