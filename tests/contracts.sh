#!/usr/bin/env bash
# From a checkout with both engines, Node, Rust, Python and aptos on PATH.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/python"
(
  cd evm
  npm ci --ignore-scripts
  npm test
  npm run check -- stateright
  npm run check -- stateright-tl
)
cargo test --locked --manifest-path soroban/Cargo.toml
cargo build --locked --manifest-path soroban/Cargo.toml
cargo build --locked --manifest-path soroban/Cargo.toml --lib --target wasm32v1-none --release
python3 soroban/test_counter.py
aptos --version
python3 -m unittest discover -s move -v
python3 move/counter.py both
sui --version
python3 sui/test_badge.py
