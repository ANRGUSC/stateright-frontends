#!/usr/bin/env bash
# Run the conformance suites of earlier releases, with their own clients in all
# six languages, against the engines of this checkout. Build the engines first.
# Usage: bash tests/compat.sh v0.6.0 v0.5.0
set -euo pipefail
root=$PWD
export GSON="$root/bin/gson.jar"
make -s "$GSON"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
for tag in "$@"; do
  git rev-parse -q --verify "refs/tags/$tag" > /dev/null || git fetch -q --depth 1 origin tag "$tag"
  old="$work/$tag"
  mkdir "$old"
  git archive "$tag" | tar -x -C "$old"
  for engine in engine engine-upstream; do
    mkdir -p "$old/$engine/target/release"
    cp "$root/$engine"/target/release/stateright-* "$old/$engine/target/release/"
  done
  # -o keeps make from building the old engines over these.
  make -s -C "$old" -o engines -o engine -o upstream examples labs > /dev/null
  (
    cd "$old"
    export PATH="$old/engine/target/release:$old/engine-upstream/target/release:$PATH"
    python3 tests/conformance.py
    python3 tests/labs.py
    for engine in engine/target/release/stateright-engine engine-upstream/target/release/stateright-upstream; do
      cmp "$engine" "$root/$engine"
    done
  )
  echo "Clients of $tag pass with the engines of this checkout"
done
