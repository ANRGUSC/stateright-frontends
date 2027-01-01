# Installation

Start with **one engine installation and one language package**. Both engines run locally, and the host library owns the protocol callbacks. Use the latest [GitHub release](https://github.com/ANRGUSC/stateright-frontends/releases/latest) for prebuilt engines and language packages or build a checkout.

Install the library and engine bundle from the same release. Libraries from v0.6.0 on use `stateright/2`, which v0.5.0 and older engines reject. Newer engines still accept `stateright/1` clients. The v0.5.0 and v0.6.0 libraries are tested with the v0.7.0 engines. Rebuild local harnesses and generate fresh evidence when upgrading from an earlier version.

## Install checker executables

Extract the engine ZIP for your operating system and CPU into a single directory. The archive includes stateright-engine (TL), stateright-upstream (original Stateright), stateright-both (comparison), and stateright-history (history checking). Keep them together. Compare the archive's SHA-256 digest with SHA256SUMS from the release. On Unix, mark all four files executable and add the directory to PATH. For example, after extracting into $HOME/.local/bin run the following commands.

```sh
chmod +x "$HOME/.local/bin/stateright-engine" "$HOME/.local/bin/stateright-upstream" "$HOME/.local/bin/stateright-both" "$HOME/.local/bin/stateright-history"
export PATH="$HOME/.local/bin:$PATH"
command -v stateright-engine stateright-upstream stateright-both stateright-history
```

In Windows PowerShell, extract into a dedicated directory, then use `$env:Path = "$HOME\stateright;$env:Path"` if the executables are in that folder. Run `Get-Command stateright-engine,stateright-upstream,stateright-both,stateright-history` to confirm.

## Optional Sanguine-TL backend

On Linux x86-64, follow [the Sanguine-TL installation guide](sanguine.md) to install `sanguine-engine` separately. The default checker is unchanged. Source-build the Rust engines from the same revision to obtain `stateright-all`, then select `all` to compare the three engines.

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

The v0.7.0 bundle includes a [Stateright-TL revision newer than v0.4](https://github.com/ANRGUSC/stateright-tl/tree/76d1be335c93623762902beef56d3dcf3889b50d) and nested CTL* support through its `ctlstar` query. It accepts state predicates, with optional weak and strong fairness; original Stateright does not implement that query. The same bundle includes `stateright-history`. Keep all comparison executables at the same Frontends revision.

## Pick your general-purpose language

| Library | Quick start from the checkout | What the examples need |
|---|---|---|
| [Go](go.html) | `go -C go run ./examples/lab delivery both 0` | Go 1.23+ |
| [C](c.html) | `make -C c install PREFIX="$HOME/.local"` | C11, json-c and zlib for the lab |
| [C++](cpp.html) | `make -C cpp install PREFIX="$HOME/.local"` | C++17, C11, json-c and zlib for the lab |
| [Java](java.html) | `mvn -f java/pom.xml install` | JDK 17+, Maven |
| [Python](python.html) | `python3 -m pip install ./python` inside a virtual environment | Python 3.10+ |
| [JavaScript or TypeScript](javascript.html) | `npm install ./javascript` in the consuming project | Node 22.2+ for the lab, TypeScript for typed examples |

The shell examples use a Unix-like terminal. On macOS install json-c through Homebrew. On Windows the native clients are tested under MSYS2 UCRT64 with GCC, json-c and zlib. Use a semicolon between Windows Java classpath entries.

## First comparison

With Python installed, run `python3 python/lab.py delivery both 0`. Expect two states, three completed edges, depth one, and the following results.

```text
safe=Verified possible=Witness live=Violated weak=Verified strong=Verified
```

The sender can keep losing its packet. The witness shows that delivery can happen. The liveness counterexample shows why delivery need not happen. Fairness on the continuously enabled delivery step removes the loss-only execution.

## Install from release files

Keep the downloaded files in one directory and run these commands there. Each language is independent.

- **Python:** `python3 -m pip install ./stateright_frontends-0.7.0-py3-none-any.whl` inside a virtual environment.
- **JavaScript or TypeScript:** `npm install /path/to/anrgusc-stateright-0.7.0.tgz` in the consuming project.
- **Java:** `mvn install:install-file "-Dfile=stateright-0.7.0.jar" "-DpomFile=stateright-0.7.0.pom"`, which needs both the JAR and the POM. Then declare `org.anrgusc:stateright:0.7.0` as a dependency.
- **C:** `tar -xzf stateright-c-0.7.0.tar.gz && make -C c install PREFIX="$HOME/.local"`.
- **C++:** `tar -xzf stateright-cpp-0.7.0.tar.gz && make -C cpp install PREFIX="$HOME/.local"`. This bundle also holds the C directory that it needs. Extract it in a directory of its own.
- **Go:** `go get github.com/ANRGUSC/stateright-frontends/go@v0.7.0` from a consumer module. To use the source tarball instead, extract it and run `go mod edit -replace=github.com/ANRGUSC/stateright-frontends/go=/path/to/go`, then `go mod tidy`.

On macOS the compiler does not search Homebrew's directories by default. Add `CPPFLAGS="$(pkg-config --cflags json-c)"` to the `make` commands and compile your harness with `$(pkg-config --cflags --libs json-c)`. On Windows run the C and C++ commands in the MSYS2 UCRT64 shell, with its `make` package installed.

## Install the Blood frontend

Use the source checkout, Blood 0.0.28, Clang 16+ and Git on Linux x86-64. The [Blood guide](blood.html) shows how to run an existing `verify.Spec`, grant the package process access and reproduce the multi-step recovery test. The compiler and library are separate from the six release packages.

## Install the Rattle worker adapter

The experimental Rattle frontend runs from a source checkout and is not one of the release packages. Use the [Rattle guide](rattle.html) for the exact upstream compiler revision, required interfaces, engine commands and the optional guarded preview. The adapter compiles a Rattle model once and invokes it via Python for each successor request. It requires Linux x86-64, Python 3.11+, and the Python client on `PYTHONPATH` or installed in your environment.

## TLA+ specifications (experimental)

The [TLA+ frontend](tla.html) is a standalone source-checkout tool for existing specifications. It uses Stateright-TL, including branching-time queries, rather than the general-purpose language packages.

## Smart contract frontends (experimental)

Start with the current source checkout and follow the runtime-specific guides for [Solidity](evm.html), [Soroban (Rust)](soroban.html), [Aptos Move](move.html) and [Sui Move](sui.html). The guides identify the required runtime versions, compiler setup and bounded application examples. These are separate from the six-language lesson suite. Checks cover the declared finite histories and their assumptions.
