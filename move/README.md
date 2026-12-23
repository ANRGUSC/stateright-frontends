# Experimental Aptos Move frontend

## Signed transactions in a local ledger

[allocation.py](allocation.py) publishes a [Move package](allocation/sources/allocation.move)
into an offline Aptos simulation. Alice and Bob compete for the final unit.
Each claim increments an awards counter before checking the available supply.
The losing transaction must roll back that write. A successful call stores
a receipt under the signer's address.

With Python 3.10+, Aptos CLI 9.7.0 and the three checker executables
(`stateright-engine`, `stateright-upstream`, `stateright-both`) on PATH,
run from the repository root.

```sh
PYTHONPATH=python python3 move/allocation.py both
PYTHONPATH=python python3 -m unittest discover -s move -v
```

The seven histories include the initial ledger, each first claimant, and
all four two-call schedules. Both engines check conservation and the award
count. A second claim witnesses Move abort 7. Bob going first refutes the
deliberately false claim that Alice always wins. Replay executes the VM
transactions again from the saved predecessor sessions.

### Reusing the ledger adapter

Use `with ledger(...) as model` from [ledger.py](ledger.py) and complete all
checks and replay inside the context. See [allocation.py](allocation.py) for
a full example.

- Supply a standalone package with `Move.toml` and `sources/`. Use the
  named address `publisher` for its modules. Include that actor in your
  account list. The CLI creates fresh temporary signers and funds each
  with 10 simulated APT at local genesis. No external account is needed.
- Supply setup calls, a dictionary mapping action names to `Call` values
  and a depth. Each call names a signer and a `module::entry` function.
  Arguments use CLI syntax such as `u64:1`. Use `address:@bob` to pass
  Bob's generated address. Each action is offered at every nonterminal
  history. Explicitly allow expected abort codes in the entry module.
  Unexpected VM failures or discarded transactions stop the check.
- List observations as ordered `(actor, "module::Resource")` pairs. Read
  them with `state.resource(index)` (None if absent). The last transaction's
  gas usage and allowed abort code are `state.gas` and `state.abort`.
  Each state retains its complete action history. Matching resource views
  alone cannot justify merging two ledgers.

Each branch copies its parent's complete CLI simulation directory, including
unobserved state. The cost grows exponentially with depth. Each check covers
one local genesis, the sampled signer identities and the chosen finite
schedules. Use deterministic contracts independent of wall time, randomness
and transaction hashes. This harness does not advance epochs or model
consensus, remote network state or arbitrary transaction ordering beyond
the declared actions. The session commands are beta and tested with CLI 9.7.0.

## Four signed application models

Run `PYTHONPATH=python python3 move/test_applications.py` from the repository
root using the same CLI and engines as the allocation example. Each test
publishes the [application package](applications/sources/) into a fresh
simulation. The [driver](test_applications.py) checks all action sequences
through the stated depth, including retries and aborted calls. Both engines
must agree on the state count and verdicts. Each case re-executes its witness
and the counterexample to an intentionally false claim.

| Model | Scenarios | Histories | Checks and example counterexample |
|---|---|---:|---|
| Escrow | Buyer releases or seller refunds, depth 2 | 7 | First settlement determines the only payout. Refund first refutes the claim that the seller never refunds. |
| Token | Alice sends four or Bob returns two, depth 2 | 7 | Balances plus fees equal the eight issued units. Bob going first causes an abort that rolls back the fee. |
| Auction | Alice bids four, Bob bids seven or publisher closes, depth 2 | 13 | Funds are conserved and the winning bid is held or paid out. Bob outbids Alice and her balance is restored. |
| Multisig | Alice or Bob approves a payment, depth 3 | 15 | Two distinct approvals pay seven once. A repeated vote by one signer cannot trigger execution. |

The contracts use integer accounting units stored in publisher resources.
Simulated APT pays transaction gas separately. Each role is bound to its
configured account by a temporary Move resource created under the actual
signer and removed under the expected address in the same transaction.
The tested actions use the assigned signers. The multisig is a two-of-two
approval workflow for one proposal. The auction schedules include either
outbidding or settlement within two steps. The suite does not cover arbitrary
amounts or users, time-based expiry, or external token framework integration.

## Pure finite transition tables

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
The pure integration tests skip if Aptos is missing. The driver requires it.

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
for encoding all relevant state and choices. This table adapter covers pure
Move functions without external dependencies. It does not simulate ledger
transactions, storage, gas or signers, or produce a Move Prover proof.

## Generated tests for eight upstream Move examples

Run from the repository root with Python 3.10+, GNU tar, curl, Aptos CLI
9.7.0, Sui CLI 1.86.1 and all three checker executables on PATH.

```sh
bash move/upstream.sh
```

The script streams two source archives into a temporary directory. It
extracts only the example sources and local framework trees from
[aptos-core](https://github.com/aptos-labs/aptos-core/tree/0db62748b7f8bc5d3466f6d20b7e30dff9260918/aptos-move/move-examples)
and [sui](https://github.com/MystenLabs/sui/tree/a303423c935923b65499483aaf0a6c53b376cf37/examples/move).
[upstream.sha256](upstream.sha256) pins every subject file. Each JSON line
reports one module, its source digest, generated histories and both traces.
No live ledger or wallet is required.

| Chain | Upstream module | What the generated Move test checks |
|---|---|---|
| Aptos | Basic coin | Both balances after transferring one or two units out of eight |
| Aptos | Ring deque | Length and pop order after front and back insertions |
| Aptos | NFT DAO bucket table | Length and removed values for distinct keys |
| Aptos | Post-mint NFT big vector | Length and last-in-first-out order across two-element buckets |
| Sui | Shared counter | Creator and value after increments and owner writes |
| Sui | Object basics | Sender inventory and stored value after writes and transfers |
| Sui | Color object | All RGB channels after direct writes and copies |
| Sui | Simple warrior | ID of the last sword returned after equipping and replacing swords |

These are upstream educational and library modules. Each has a reviewed
two-action recipe in [profiles.py](profiles.py) or
[profiles_sui.py](../sui/profiles_sui.py). [conformance.py](conformance.py)
recognizes a supported module and checks public names. The Move compiler
checks types and visibility against the unmodified source. A new module
needs its own setup, actions and expected observations. The generated
unit tests cover the empty history and all schedules through depth three,
15 per module and 120 total. The driver requires a successful CLI exit and
exactly one pass per generated test. Upstream tests do not count toward
the total.

Both engines traverse the confirmed history table. The integer observation
is the transferred amount or sum of inserted values on Aptos. On Sui it is
the counter, twice the owner index plus the stored bit, a color index, or
the number of successful equips. The check requires an observation between
zero and twice the history length, a mixed-action witness and a violation
of a deliberately false claim that the observation stays zero. The driver
replays both traces per module against the table, 16 traces in all.
The tests check selected API behavior within these bounds. They omit
deployment, fees, consensus and unselected entry points.

To keep a fresh checkout for individual runs, supply an empty directory.
The following commands run the benchmark once, generate a plan for the
counter, then check and reproduce its recorded result.

```sh
tree=$(mktemp -d)
bash move/upstream.sh "$tree"
export PYTHONPATH=python
python3 move/conformance.py init "$tree/examples/move/basics/sources/counter.move" "$tree/counter.json" --chain sui
python3 move/conformance.py check "$tree/counter.json" --chain sui
python3 move/conformance.py replay "$tree/counter.json" --chain sui
python3 -m unittest discover -s move -p test_conformance.py
```

Use `--chain aptos` for Aptos sources. Keep the tree in place. The plan
records absolute source and framework paths. Check writes a sibling
`.result.json` file. Replay validates the plan, reruns the CLI and both
engines and compares the regenerated traces with that file. To repeat
all checks against retained sources use
`PYTHONPATH=python python3 move/conformance.py benchmark "$tree"`.
