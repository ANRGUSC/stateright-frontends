# Installation

Start with **one engine installation and one language package**. Both engines run locally, and the host library owns the protocol callbacks. Use the latest [GitHub release](https://github.com/ANRGUSC/stateright-frontends/releases/latest) for prebuilt engines and language packages or build a checkout.

## Install checker executables

Extract the engine ZIP for your operating system and CPU into a single directory. The archive includes goright-engine (TL), goright-upstream (original Stateright) and goright-both (comparison). Keep them together. Compare the archive's SHA-256 digest with SHA256SUMS from the release. On Unix, mark all three files executable and add the directory to PATH. For example, after extracting into $HOME/.local/bin run the following commands.

```sh
chmod +x "$HOME/.local/bin"/goright-*
export PATH="$HOME/.local/bin:$PATH"
command -v goright-engine goright-upstream goright-both
```

In Windows PowerShell, extract into a dedicated directory, then use `$env:Path = "$HOME\stateright;$env:Path"` if the executables are in that folder. Run `Get-Command goright-engine,goright-upstream,goright-both` to confirm.

## Get the examples

```sh
git clone https://github.com/ANRGUSC/stateright-frontends.git
cd stateright-frontends
```

For a source build use Rust 1.90, Cargo and Git. Skip this step if you installed the binaries above.

```sh
cargo install --locked --path engine
cargo install --locked --path engine-upstream
export PATH="$HOME/.cargo/bin:$PATH"
```

## Pick your language

| Library | Quick start from the checkout | What the examples need |
|---|---|---|
| [Python](python.html) | `python3 -m pip install ./python` inside a virtual environment | Python 3.10+ |
| [Go](go.html) | `go -C go run ./examples/lab delivery both 0` | Go 1.23+ |
| [C](c.html) | `make -C c install PREFIX="$HOME/.local"` | C11, json-c and zlib for the lab |
| [C++](cpp.html) | `make -C cpp install PREFIX="$HOME/.local"` | C++17, C11, json-c and zlib for the lab |
| [Java](java.html) | `mvn -f java/pom.xml install` | JDK 17+, Maven |
| [JavaScript or TypeScript](javascript.html) | `npm install ./javascript` in the consuming project | Node 22.2+ for the lab, TypeScript for typed examples |

The shell examples use a Unix-like terminal. On macOS install json-c through Homebrew. On Windows the native clients are tested under MSYS2 UCRT64 with GCC, json-c and zlib. Use a semicolon between Windows Java classpath entries.

## First comparison

With Python installed, run `python3 python/lab.py delivery both 0`. Expect two states, three completed edges, depth one, and the following results.

```text
safe=Verified possible=Witness live=Violated weak=Verified strong=Verified
```

The sender can keep losing its packet. The witness shows that delivery can happen. The liveness counterexample shows why delivery need not happen. Fairness on the continuously enabled delivery step removes the loss-only execution.

## Install from release files

Pass the downloaded wheel to `python3 -m pip install` or the npm tarball to `npm install`. The native source bundles contain Makefiles. Keep the sibling C directory in the C++ bundle when installing. For Java, save both the JAR and the POM in the current directory and use `mvn install:install-file -Dfile=stateright-0.2.0.jar -DpomFile=stateright-0.2.0.pom`. For Go, use `go get github.com/ANRGUSC/stateright-frontends/go@v0.2.0` from a consumer module with repository access.

## Migrate from GoRight

Change the import to `gr "github.com/ANRGUSC/stateright-frontends/go"` and run `go mod tidy`. Keep the same Go model, workers, executable names and wire version. The Raft experiment lives in `go/examples/raft`. Direct maintenance and issue reports to [stateright-frontends](https://github.com/ANRGUSC/stateright-frontends).
