# Experimental Aptos Move frontend

The [counter](counter.move) accepts two increments before it must reset. The
[driver](counter.py) uses the existing Python client to check its finite graph
and replay traces. With Python 3.10+, [Aptos CLI 9.7.0](https://github.com/aptos-labs/aptos-core/releases/tag/aptos-cli-v9.7.0)
and the [checker executables](../README.md#start-with-one-library) on PATH,
run these commands from the repository root.

```sh
PYTHONPATH=python python3 -m unittest discover -s move -v
PYTHONPATH=python python3 move/counter.py stateright-tl
PYTHONPATH=python python3 move/counter.py stateright
```

Expect Verified, Witness and Violated. Two increments reach count 2 and
disprove the intentionally false claim that the count stays below capacity.
The two integration tests skip if Aptos is missing. The driver requires it.

## Supply a different machine

Call `machine(source, size, actions)` from [move_model.py](move_model.py)
with a standalone Move file, a positive state count and an ordered list of
action names. The file must define module `0x42::machine` with two pure,
deterministic public functions.

- `initial(): u64` returns a state ID in `0..size-1`.
- `step(state: u64, action: u64): u64` takes a state ID and a zero-based
  action index. Return zero for a disabled action or the successor ID plus
  one for an enabled action. Represent alternatives with distinct indices.

The adapter creates a temporary package and runs `aptos move test` twice.
First it tests each candidate return value for every input, including
unreachable states. Only the matching candidate should pass. It rejects
incomplete tables, ambiguous results, aborts and out-of-range values. Then
it reruns just the matching assertions and requires a successful test suite.
This relies on the CLI's test output format and costs O(actions × states²)
tests, so keep domains small.

The checker and replay use the extracted table. The caller is responsible
for encoding all relevant state and choices. This experiment covers pure
Move functions without external dependencies. It does not simulate ledger
transactions, storage, gas or signers, or produce a Move Prover proof.
