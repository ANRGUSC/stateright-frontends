#!/usr/bin/env bash
# Run outside the checkout so source imports cannot mask packaging mistakes.
set -euo pipefail
root="$PWD"
dest=$(mktemp -d)
trap 'rm -rf "$dest"' EXIT
export PATH="$root/engine/target/release:$root/engine-upstream/target/release:$PATH"
make -C c install PREFIX="$dest/native"
make -C cpp install PREFIX="$dest/cxx"
python3 -m pip install --disable-pip-version-check --target "$dest/py" ./python
npm pack ./javascript --pack-destination "$dest" --silent
cd "$dest"
npm install --no-audit --no-fund --ignore-scripts ./*.tgz
cp "$root/javascript/channel.js" channel.mjs
node channel.mjs stateright
cp "$root/python/channel.py" .
PYTHONPATH="$dest/py" python3 channel.py stateright-tl
cc -std=c11 -Inative/include "$root/c/channel.c" -Lnative/lib -lstateright -ljson-c -o example-c
c++ -std=c++17 -Icxx/include "$root/cpp/channel.cpp" -Lcxx/lib -lstateright -ljson-c -o example-cpp
./example-c stateright
./example-cpp stateright-tl
go mod init example.org/smoke
go mod edit -replace "github.com/ANRGUSC/stateright-frontends/go=$root/go"
cp "$root/go/examples/retry/main.go" .
go mod tidy
go run .
classpath="$HOME/.m2/repository/org/anrgusc/stateright/0.2.0/stateright-0.2.0.jar:$HOME/.m2/repository/com/google/code/gson/gson/2.13.2/gson-2.13.2.jar"
javac -cp "$classpath" -d . "$root/java/Channel.java"
java -cp ".:$classpath" Channel stateright
