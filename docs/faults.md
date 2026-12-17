# Bounded fault campaigns

[The fault harness](../python/stateright/faults.py) enumerates deterministic changes to a small environment. A protocol transition reads both snapshots and the command. This separation lets the same environment test different implementations, for example a lock service with and without fencing.

## Run the paired examples

Build the engines from the repository root.

```sh
make engines
export PATH="$PWD/engine/target/release:$PWD/engine-upstream/target/release:$PATH"
python3 python/fault_examples.py
python3 -m unittest discover -s python -p 'test_faults.py'
```

The [three models](../python/fault_examples.py) deliberately vary one policy. The expected result for each baseline is **Violated**, with a replayable trace. The expected result for each hardened case is **Verified** within the listed scenarios.

| Contract | Baseline | Hardened choice |
|---|---|---|
| Once a new lease token has been accepted, reject older writers | A paused writer wakes after expiry and writes with its old token | Reject the older token at the protected resource |
| One increment per request ID | First request applied or lost, reply missing, client retries | Remember previously applied IDs |
| An acknowledged value survives restart | Acknowledge the cached write, then crash | Sync before acknowledging |

These baselines are examples. To audit defaults, capture the actual release, documented contract, unmodified configuration and a confirming successful trace first. Run identical schedules under those defaults and under each explicit policy change. Check that an event such as the second delivery or successful restart really occurs with a reachability witness. A safety pass alone can hide an unreachable operation.

## Compose a model

The Python package includes `stateright.faults`. From a checkout, set `PYTHONPATH=python`. Each list is one stage with ordered alternatives. Disabled commands yield no edge. Use an explicit idle alternative if a phase can be skipped. A snapshot with no enabled commands is a dead end. Include required progress checks so that an accidentally blocked schedule fails visibly.

```python
import stateright as sr
from stateright.faults import campaign

def receive(log, before, command, after):
    if command[0] == "deliver":
        return log + (before.packets[command[1]][2],)
    return log

m = campaign(2, [
    [("send", 0, 1, "A")],
    [("cut", 0, 1), ("cut", 1, 0)],
    [("deliver", 0), ("drop", 0)],
], initial=(), transition=receive)
report = m.check(
    sr.reachable("receive A", lambda s: s.app == ("A",)),
    sr.invariant("always delivered", lambda s: s.stage != 3 or s.app == ("A",)),
)
assert [r.verdict for r in report.results] == ["Witness", "Violated"]
```

The reducer must be deterministic and return an immutable hashable application snapshot. Use `s.world` for the environment and `s.app` for application data. Stage counts start at zero. Schedule depth bounds the number of faults, packets and restarts. For a dynamically determined workload call `World.initial(n)` and `world.step(command)` directly from a model's successor function and maintain your own finite budgets.

If an assertion in the target implementation is a modeled failure, set `trap_assertions=True` and check `sr.invariant("no assertion", lambda s: s.hazard is None)`. The terminal hazard retains the incoming action, post-environment snapshot, pre-call application state and assertion message. Keep the message stable across replays. The default propagates assertion failures. Other Python exceptions, malformed commands and bridge failures always abort the run. For external workers, distinguish an explicit target assertion from a worker transport failure before recording a hazard.

## Command vocabulary

Peer and packet indices start at zero. All peers start running as members, at version 1, with empty cache and disk. The single shard starts on peer 0. Each command is an array with the verb followed by the listed arguments.

| Commands | Effects |
|---|---|
| `send src dst payload`, `deliver i`, `drop i`, `duplicate i` | A running sender appends a packet. Offer all queue indices to explore reordering. Deliver and drop remove that packet, duplicate appends a copy. The reducer sees the packet in the prior world. |
| `cut src dst`, `heal src dst` | Block or restore delivery in one direction, including queued messages. Loss requires a drop. Add the reverse direction explicitly for a symmetric partition. |
| `pause p`, `resume p`, `skew p delta` | Pause execution and delivery to the process, or resume it. Add a signed integer to a local clock, even during a pause. The application interprets clock values. |
| `acquire p`, `expire`, `use p` | A running member acquires a free lease with a new token. Expiry releases the lease but preserves the old local token. A running process can present any retained token. The reducer decides acceptance. Expiry is an explicit event independent of clock jumps. |
| `write p value`, `sync p`, `corrupt p value` | Change a single volatile value, flush it, or replace the disk value on one peer without changing the cache. Supply explicit corruption candidates. |
| `crash p`, `restart p` | Lose cache and local lease token, then restore from disk on restart. Queued packets survive and a held lease remains until expiry. |
| `invoke id`, `timeout`, `retry id`, `ack` | One outstanding operation. Retry requires a timeout and reuses the same ID. Schedule network delivery and application effects separately to distinguish a lost request from a lost reply. |
| `join p`, `leave p`, `move p`, `finish p`, `upgrade p` | Change membership. Begin and complete migration to a running member. Upgrade a stopped process by one version. Track actual data transfer, quorum rules and wire compatibility in application state. |
| `idle` | Advance a stage without mutating the environment. |

This environment abstracts timing, storage, migration and network behavior. It does not execute kernel faults or establish production durability. The examples exercise bounded schedules, so they cannot establish unbounded liveness.

## Reuse from other languages

Run `PYTHONPATH=python python3 -m stateright.faults` once. Send one JSON object per line to stdin. Each request specifies the initial peer count, the exact prefix to replay and ordered candidate commands.

```json
{"count":2,"prefix":[["send",0,1,"A"],["cut",0,1]],"choices":[["deliver",0],["drop",0],["heal",0,1]]}
```

Each reply has `world` and `actions`. Each enabled action has `command` and its successor `world`. Here drop and heal are enabled, in that order. Action labels in the Python harness use compact JSON arrays. The bridge is stateless and replays the prefix on each request. Retain application state in the calling frontend, update it on each action and intern all future-relevant state, including any remaining fault budget. Reject a missing reply or nonzero exit. This helper runs alongside the regular checker and leaves the `stateright/1` protocol unchanged.
