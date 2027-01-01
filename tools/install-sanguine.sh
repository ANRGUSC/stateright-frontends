#!/usr/bin/env bash
# Install the native worker and its protocol bridge from a pinned Sanguine checkout.
set -euo pipefail
if [[ $# -lt 1 || $# -gt 2 ]]; then
    echo "usage: bash tools/install-sanguine.sh SANGUINE_CHECKOUT [BIN_DIRECTORY]" >&2
    exit 2
fi
src="$(cd "$1" && pwd)"
bin="${2:-$HOME/.local/bin}"
mkdir -p "$bin"
bin="$(cd "$bin" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
(
    cd "$src"
    blood pkg fetch
    blood build --release --frozen wire.main -o "$tmp/sanguine-worker"
)
install -m 755 "$tmp/sanguine-worker" "$bin/sanguine-worker"
install -m 644 "$src/adapter/bridge.py" "$bin/sanguine-bridge.py"
cat > "$tmp/sanguine-engine" <<'SH'
#!/bin/sh
set -eu
dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 "$dir/sanguine-bridge.py" --worker "$dir/sanguine-worker"
SH
install -m 755 "$tmp/sanguine-engine" "$bin/sanguine-engine"
echo "Installed $bin/sanguine-engine (add $bin to PATH)"
