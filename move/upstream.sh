#!/usr/bin/env bash
# Keep the two framework trees local. Only pinned archives are fetched.
set -euo pipefail
cd "$(dirname "$0")/.."
root=${1:-$(mktemp -d)}
if (( $# == 0 )); then trap 'rm -rf "$root"' EXIT; fi
mkdir -p "$root"
fetch() {
    local repo=$1 rev=$2 framework=$3 prefix=$4
    local paths=()
    while read -r hash path; do
        if [[ $path == "$prefix"* ]]; then paths+=("*/$path"); fi
    done <move/upstream.sha256
    curl --fail --silent --show-error --location "https://codeload.github.com/$repo/tar.gz/$rev" |
        tar -xz -C "$root" --wildcards --strip-components=1 "*/$framework/*" "${paths[@]}"
}
fetch aptos-labs/aptos-core 0db62748b7f8bc5d3466f6d20b7e30dff9260918 aptos-move/framework aptos-move/
fetch MystenLabs/sui a303423c935923b65499483aaf0a6c53b376cf37 crates/sui-framework/packages examples/move/
PYTHONPATH=python python3 move/conformance.py benchmark "$root"
