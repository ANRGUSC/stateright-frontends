#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
cargo build --locked --bin soroban-counter
cargo build --locked --examples --target wasm32v1-none --release
PYTHONPATH="$PWD/../python" python3 applications.py
