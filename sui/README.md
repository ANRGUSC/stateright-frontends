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
