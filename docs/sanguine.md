# Sanguine-TL backend (experimental)

[Sanguine-TL](https://github.com/ANRGUSC/sanguine-tl) has its own exact native Blood temporal checker. The frontend adapter uses its stateright/1 and stateright/2 bridge to send client-generated state and action rows. It does **not** invoke Stateright-TL or impersonate it. The response must identify the selected backend as `sanguine-tl`.

## Install

On Linux x86-64, install Blood 0.0.28 with its adjacent std-store, Clang 16+, Git and Python 3.10+ as described in the [Sanguine README](https://github.com/ANRGUSC/sanguine-tl/tree/2c51e159408d04a0556e2e2b96fc64edd854358d). From the stateright-frontends checkout:

```sh
git clone https://github.com/ANRGUSC/sanguine-tl.git ../sanguine-tl
git -C ../sanguine-tl checkout 2c51e159408d04a0556e2e2b96fc64edd854358d
bash tools/install-sanguine.sh ../sanguine-tl
export PATH="$HOME/.local/bin:$PATH"
python3 -m pip install ./python
python3 python/channel.py sanguine-tl Terminal 4 0
```

The installer builds the native worker and copies the protocol bridge and launcher into the chosen bin directory. No Rust checker is required to run Sanguine alone. For three-way comparison also build the Rust engines from the same Frontends checkout (`make engines`, or `cargo install --locked --path engine` and `cargo install --locked --path engine-upstream`). Ensure `stateright-all`, `stateright-engine`, `stateright-upstream` and `sanguine-engine` are on PATH. This is a separate optional source installation, not part of the existing multiplatform engine bundles.

## Select explicitly

Use `sr.Sanguine` in Go, `SR_SANGUINE` in C or C++, `Backend.SANGUINE` in Java, `backend="sanguine-tl"` in Python (including Rattle), `{backend: "sanguine-tl"}` in JS/TS, or `.Sanguine` in Blood. For the six language channel drivers, pass `sanguine-tl` as the backend argument. The default remains Stateright-TL; `both` still compares the two Rust engines. Use `all` (`sr.All`, `SR_ALL`, `Backend.ALL`, `backend="all"`, `{backend: "all"}`, or `.All`) to compare all three.

The standalone TLA+ tool has a separate in-process Rust integration and is not covered by this backend selector. Python asyncio's standalone internal scheduler also remains unchanged.

## Verification semantics and evidence

The bridge handles invariants, reachability, recovery, LTL with transition atoms and weak/strong fairness, and CTL* with state atoms. It uses the selected Terminal or Tlc completion, checks graph and product bounds, and re-requests witness rows and independently checks LTL lassos and fairness. Unsupported queries or exhausted limits are Inconclusive, not proof. Process and replay errors fail the check. The native checker is experimental, not formally verified; agreement is evidence, not a proof of correctness.

Enable `SR_RECORD` and `SR_REPLAY` to save and compare evidence. A recording has a distinct `sanguine` report; inspect it with `python3 tools/inspect_trace.py recording.json`. This checks the recorded traces, not universal claims. For three-engine comparison, select `all` (for example, `python3 python/channel.py all Terminal 4 0`). The comparison executable independently invokes the three engine processes and compares ordered successor rows and graph statistics. Every query needs agreement from all three for a decisive combined verdict; any conflicting decisive pair fails the run even if the third result is Inconclusive. A missing checker or protocol error fails the run. The raw response includes per-query verdicts under `comparison`; `SR_RECORD` retains all three reports. As with `both`, the combined witness uses TL's trace. With `SR_CACHE_ROWS=1`, subsequent engines receive cached rows; otherwise rows are re-requested. The existing `both` mode still invokes the two Rust checkers only.

The optional conformance suite runs the original six client examples with all three checkers, and the Blood channel driver separately; it checks weak versus strong fairness, both completion modes, replay and graph limits.

```sh
make examples
python3 tests/conformance.py --sanguine
python3 tests/sanguine.py
```
