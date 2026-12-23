# Soroban (experimental)

Check a native Rust contract using [Soroban SDK testutils](https://docs.rs/soroban-sdk/23/soroban_sdk/struct.Env.html) and the existing Python client. The worker registers the counter in a fresh local test environment, invokes the SDK-generated client for every call in order, then reads instance storage through the contract. No network account or Stellar CLI is needed.

From the repository root, use Rust 1.90, Python 3.10+ and both [checker executables](../docs/install.md) on PATH. Use Cargo's default target directory.

```sh
cargo test --locked --manifest-path soroban/Cargo.toml
cargo build --locked --manifest-path soroban/Cargo.toml
soroban/target/debug/soroban-counter inc inc reset inc
export PYTHONPATH="$PWD/python"
python3 soroban/counter.py stateright-tl
python3 soroban/counter.py stateright
python3 soroban/test_counter.py
```

The worker command prints 1. Both checks explore 15 histories through three calls. The count stays between zero and the number of calls. A witness shows that reset after an increment returns zero. The deliberately false bound of one fails after two increments. The client replays reported traces by executing the worker again.

## Adapting the example

Pass a worker path, ordered action names and a finite depth to `frontend.model`. The worker receives one argument per call and must print one integer, including for the empty history. Implement contract setup and dispatch in Rust and write predicates over `state.calls` and `state.value` in Python. A trap, invalid output, nonzero exit or 30-second process timeout aborts exploration. Model expected contract errors explicitly in the worker if they are part of the scenario.

The full history remains in the state key even when observations match. This preserves hidden state for deterministic executions but costs exponentially many histories. Fix all inputs, including any ledger or authorization choices. The example covers only the specified native calls and depth. It does not check compiled Wasm, network execution, ledger progression or transaction fees.
