#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
mkdir -p assets
base=https://raw.githubusercontent.com/makehumancommunity/mpfb2/d9648f3257a0b9712281d466245f30d656250154
pack=https://files.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip

fetch() {
    local name=$1 url=$2 digest
    digest=$(awk -v name="$name" '$2 == name { print $1 }' assets.sha256)
    if printf '%s  %s\n' "$digest" "assets/$name" | sha256sum --check --status; then
        return
    fi
    curl --fail --location --silent --show-error --retry 2 "$url" --output "assets/$name.part"
    printf '%s  %s\n' "$digest" "assets/$name.part" | sha256sum --check
    mv -- "assets/$name.part" "assets/$name"
}

fetch base.obj "$base/src/mpfb/data/3dobjs/base.obj"
fetch LICENSE.md "$base/LICENSE.md"
fetch rig.default.json "$base/src/mpfb/data/rigs/standard/rig.default.json"
fetch weights.default.json "$base/src/mpfb/data/rigs/standard/weights.default.json"
fetch system.zip "$pack"
mapfile -t entries < <(tr -d '\r' < system-files.sha256 | awk '{ print $2 }')
unzip -oq assets/system.zip "${entries[@]}" -d assets
(cd assets && tr -d '\r' < ../system-files.sha256 | sha256sum --check)
