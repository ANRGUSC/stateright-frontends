#!/usr/bin/env bash
# Build every package again from a fresh clone in another directory and compare
# it with the files in DIST. Usage: bash tests/reproduce.sh DIST
set -euo pipefail
dist=$(realpath "$1")
second=$(mktemp -d)
trap 'rm -rf "$second"' EXIT
git clone --quiet --no-local . "$second/again"
cd "$second/again"
make docs
mvn --batch-mode --quiet -f java/pom.xml package
bash tools/packages.sh
python3 tools/bundle.py
# Compare the executables by themselves too, to tell them from their archive.
unpack() {
  mkdir "$2"
  python3 -m zipfile -e "$1"/stateright-linux-*.zip "$2"
}
unpack "$dist" "$second/first-zip"
unpack dist "$second/second-zip"
different=0
compare() {
  if cmp "$1" "$2"; then
    echo "identical  $(sha256sum "$2" | cut -c-64)  $(basename "$2")"
  else
    echo "DIFFERENT  $(basename "$2")"
    different=1
  fi
}
for f in "$second"/second-zip/stateright-*; do compare "$second/first-zip/$(basename "$f")" "$f"; done
for f in dist/*; do compare "$dist/$(basename "$f")" "$f"; done
test "$(ls dist | wc -l)" = 9
exit $different
