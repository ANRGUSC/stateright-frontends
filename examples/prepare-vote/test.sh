#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
cargo fmt -- --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
cargo build --locked
driver="${CARGO_TARGET_DIR:-target}/debug/prepare-vote"
python3 check.py "$driver"
python3 check.py "$driver" --clean
python3 check.py "$driver" --no-retry
python3 check.py "$driver" --flip-report
