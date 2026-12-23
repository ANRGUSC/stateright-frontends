#!/usr/bin/env bash
# From a checkout with both engines, Node, Rust, Python and aptos on PATH.
set -euo pipefail
cd "$(dirname "$0")/.."
reports=$(mktemp)
trap 'rm -f "$reports"' EXIT
export PYTHONPATH="$PWD/python"
(
  cd evm
  npm ci --ignore-scripts
  npm test
  npm run check -- stateright
  npm run check -- stateright-tl
  npm run applications | tee -a "$reports"
)
cargo test --locked --manifest-path soroban/Cargo.toml
cargo build --locked --manifest-path soroban/Cargo.toml
cargo build --locked --manifest-path soroban/Cargo.toml --lib --target wasm32v1-none --release
python3 soroban/test_counter.py
bash soroban/applications.sh | tee -a "$reports"
aptos --version
python3 -m unittest discover -s move -v | tee -a "$reports"
python3 move/counter.py both
sui --version
python3 sui/test_badge.py
python3 sui/applications.py | tee -a "$reports"
python3 tests/contract_matrix.py "$reports"
