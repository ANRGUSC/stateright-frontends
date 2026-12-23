#!/usr/bin/env bash
# Run from another directory to catch accidental dependencies on the caller's cwd.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
cli="$root/stateright-contract"
exercise() {
    "$cli" init "$1" "$2" "$1.json"
    if "$cli" init "$1" "$2" "$1.json" 2>/dev/null; then
        echo "overwrote a plan" >&2
        exit 1
    fi
    "$cli" check "$1" "$1.json"
    "$cli" replay "$1" "$1.json"
}
exercise solidity "$root/evm/Counter.sol"
exercise soroban "$root/soroban/target/wasm32v1-none/release/examples/pause.wasm"
