#!/usr/bin/env bash
# Compile unchanged upstream sources with the same SDK as the local test host.
set -euo pipefail
cd "$(dirname "$0")"
rev=b46f4e0c9dccc9e51980b559915f52d8b94e9236
archive=target/contracts.tar.gz
mkdir -p target/upstream
if [[ ! -f "$archive" ]]; then
    curl -fsSL "https://codeload.github.com/stellar/soroban-examples/tar.gz/$rev" -o "$archive"
fi
echo "745f442b524eb59cb3ffa51b7c215731c53c34620a7c2422a695917263ea0933  $archive" | sha256sum -c - >&2
tar xf "$archive" --strip-components=1 -C target/upstream
cp Cargo.lock target/upstream/
{
    sed '/^\[lib\]/,/^crate-type/d; /^\[\[example\]\]/,$d; s/^soroban-sdk = "23"/soroban-sdk = { version = "23", features = ["alloc"] }/' Cargo.toml
    for name in alloc auth custom_types errors events hello_world increment logging other_custom_types pause; do
        printf '\n[[example]]\nname = "%s"\npath = "%s/src/lib.rs"\ncrate-type = ["cdylib"]\n' "$name" "$name"
    done
} > target/upstream/Cargo.toml
cargo build --locked --manifest-path target/upstream/Cargo.toml --target-dir target \
    --target wasm32v1-none --examples --release
cargo build --locked --target-dir target
PYTHONPATH=../python python3 generate.py benchmark
