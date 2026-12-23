# Soroban contract checks (experimental)

Run the [same contract](src/lib.rs) as native Rust or as compiled WebAssembly in
the [Soroban SDK test host](https://docs.rs/soroban-sdk/23/soroban_sdk/struct.Env.html).
The Python client asks the Rust worker for each observation. In Wasm mode the
worker registers the specified bytes directly with the host. A missing or
invalid module stops the run. No network account or Stellar CLI is needed.

## Run both modes

Start in the repository root with Rust 1.90, Python 3.10+, both
[checker executables](../docs/install.md) on PATH and the default Cargo target directory.

```sh
rustup target add wasm32v1-none
cargo build --locked --manifest-path soroban/Cargo.toml --lib --target wasm32v1-none --release
cargo test --locked --manifest-path soroban/Cargo.toml
cargo build --locked --manifest-path soroban/Cargo.toml
export PYTHONPATH="$PWD/python"
python3 soroban/counter.py stateright-tl --wasm
python3 soroban/counter.py stateright
python3 soroban/test_counter.py
```

Both engines explore 15 histories through three calls of `inc` and `reset`.
The count stays between zero and the number of calls. A witness shows that
reset after an increment returns zero. Two increments violate the deliberately
false bound of one. The client replays traces in the selected mode.

## Explore ledger timing and arguments

The worker starts at ledger 1 and timestamp 0. The harness action
`@advance:N` adds N to the ledger sequence and five seconds per step to the
timestamp. Ordinary calls leave the clock unchanged. The contract operation
`add_after:4:2` adds four once the ledger sequence reaches two. These two
runs print 0 and 4 respectively.

```sh
worker=soroban/target/debug/soroban-counter
wasm=soroban/target/wasm32v1-none/release/soroban_counter.wasm
"$worker" --wasm "$wasm" read add_after:4:2 @advance:1
"$worker" --wasm "$wasm" read @advance:1 add_after:4:2
```

The test suite compares native and Wasm observations across all 40 prefixes
through depth three with those two actions and reset. Agreement on these
prefixes is specific to this example.

## Use another Wasm contract

From a Python driver in this directory, pass a compiled module and an observer.

```python
from counter import WORKER, WASM
from frontend import model
import stateright as sr

m = model(WORKER, ["@advance:1", "add_after:4:2", "reset"], 3,
          wasm=WASM, read="read")
report = m.check(sr.reachable("credited", lambda s: s.value == 4),
                 backend="stateright-tl")
print(report.results[0].verdict)
```

Replace `WASM` with the path to a compatible Soroban module. It must accept
registration without constructor arguments. Each action names an exported
function followed by zero or more colon-separated u32 arguments. The
observer takes no arguments and returns a u32. Only its value and the call
history are exposed to predicates. Other argument types or authorization
fixtures require adapting [the worker](src/main.rs).

Each prefix starts with a fresh environment and replays all calls before
observing the contract. The full history remains in the state key even when
observations agree. This requires deterministic inputs and grows exponentially.
Traps, malformed output, nonzero exits and 30-second process timeouts stop
exploration. The harness models local calls and chosen ledger fields.
Transaction fees, network execution, storage archival and restoration,
and signer scheduling are outside the model. A completed check covers
only the chosen depth and actions.

## Four application contracts

With the toolchain above and `stateright-both` on PATH, run the full
application suite from the repository root.

```sh
bash soroban/applications.sh
```

The script builds four separate Wasm modules. For each, [applications.py](applications.py)
explores every history through four actions, including repeated calls and
the empty history. An independent Python accounting model predicts all
four observed fields at every prefix. The checker requires agreement,
a second accounting invariant, a reachable outcome and a counterexample
to a deliberately overstrong claim. The driver compares both engines
and replays both traces by executing the Wasm again.

| Contract | Histories | Reachable outcome | Example of a false claim |
|---|---:|---|---|
| [Escrow](examples/escrow.rs) | 341 | A funded order expires at ledger 3 and the buyer reclaims the deposit | The seller never gets paid |
| [Token](examples/token.rs) | 121 | Renewing the allowance permits two delegated transfers | An allowance always fits the remaining balance |
| [Auction](examples/auction.rs) | 341 | The second bidder settles for six units | Bidder one wins every settled auction |
| [Multisig](examples/multisig.rs) | 781 | Two of three members pay the proposal without member zero | Every payout requires unanimity |

For example, approving six and transferring seven from an initial ten
leaves an allowance of six and only three units in the owner's account.
A delegated spend must satisfy both limits. The test checks this distinction
without requiring the allowance to shrink after every direct transfer.

These examples model local accounting with fixed participants and small
integer balances. Bids, votes and calls represent chosen roles. Identity,
signature checks, real asset transfers, fees and cross-contract calls are
outside the examples. A business request with an unmet precondition leaves
the state unchanged. A Wasm trap fails the check. The [observer](examples/common/mod.rs)
packs four fields into one u32 and rejects any field above 255. The
histories grow exponentially and the results cover the listed actions
and depth only.
