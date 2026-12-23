# Sui Move object histories (experimental)

Run `PYTHONPATH=python python3 sui/test_badge.py` from the repository root with
Sui CLI 1.86.1 and both checker binaries plus stateright-both on PATH. The CLI
downloads the Move framework on first use. Its temporary configuration is
discarded. All object operations run locally in Sui's test_scenario framework.

The [badge module](badge.move) mints one object for Alice. At each transaction
boundary, the owner can award a point or transfer the badge to the other
actor. A final transaction retrieves the badge from its expected owner's
inventory. A failed retrieval stops the run. The observation combines the
point count and owner index as `2 * points + owner`.

[objects.py](objects.py) generates a Move unit test for every action sequence
up to the selected depth, including the empty history. Each test checks a
Python prediction against the actual Move observation. The adapter requires
one PASS per history and a successful CLI exit before creating a model.
The negative control predicts that Alice keeps the badge after a transfer.
The adapter must reject this prediction.

The [driver](badge.py) checks the resulting 15 histories with both engines.
Award then send shows how Bob can hold a scored badge. Replay reads the
confirmed table. Rerun the driver to repeat the Move execution.

## Use with another module

Provide a self-contained `demo::machine` module with a test-only public
`observe(actions: vector<u8>): u64` function. Pass its path, ordered action
names, depth and a deterministic prediction function over tuples of names
to `checked_model`. Action bytes index that list starting at zero. Encode
all nondeterministic choices in the actions. The generated tests grow
exponentially. Each history starts from a fresh scenario. Only the selected
observations are checked. This excludes validator consensus, gas accounting,
live network effects and arbitrary transaction discovery.

## Shared object applications

Run `PYTHONPATH=python python3 sui/applications.py` with the same prerequisites.
Each fixture creates one shared object. The test harness starts a new
transaction for each action and reads the object back in a final transaction.
The Python reference functions in [applications.py](applications.py)
predict the packed observations for every prefix. The Move tests must agree
before both checkers evaluate accounting, reachability and a false claim.
Each checker trace is replayed against the confirmed history table.

| Contract | Actions | Depth | Prefixes | Observation, least significant digit first |
|---|---|---:|---:|---|
| [Escrow](apps/escrow.move) | Seller confirms, buyer settles, seller attempts settlement | 3 | 40 | Held, refunded, paid, delivered |
| [Token](apps/token.move) | Owner approves or pays, delegate pays | 3 | 40 | Balance, received, remaining allowance |
| [Auction](apps/auction.move) | Low bid, high bid, seller closes | 3 | 40 | High bid, deposits, refunds, proceeds, closed, winner |
| [Multisig](apps/multisig.move) | Three individual approvals and execution | 4 | 341 | Balance, amount paid, distinct approvals |

Amounts are accounting entries. The fixtures use small decimal fields that
each fit one digit for the stated choices. Adjust the encoding before
increasing amounts. Invalid requests leave the object unchanged. Sender
addresses come from the test transaction context. The examples omit
coin transfers, fees, real signatures and consensus. A quorum in the vault
allows a separate execution action. Multiple executions can pay only once.

## Generated tests for upstream Sui modules

Run `bash move/upstream.sh` from the repository root to exercise the upstream
shared counter, transferable object, color object and warrior examples
alongside four Aptos examples. Each Sui recipe in
[profiles_sui.py](profiles_sui.py) uses a local scenario. The compiler and
VM check 60 Sui histories. Both engines check the resulting history trees
and replay the witness and negative control for each module. See the
[shared driver instructions](../move/README.md#generated-tests-for-eight-upstream-move-examples)
for tool versions, source pins, individual plans and replay.
