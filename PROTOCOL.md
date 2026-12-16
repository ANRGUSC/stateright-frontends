# Writing a client in another language

Both Rust executables accept the same `goright/1` protocol. Start one process for one model and one batch of queries. Use one UTF-8 JSON object per line on stdin and stdout. Flush each request and reply. Keep diagnostics on stderr.

The client owns the state representation, equality, transition generator and predicates. It assigns dense nonnegative state IDs in first-seen order, starting with all initial states. Callbacks must reproduce the same rows when the engine asks for them again during trace replay. The client must abort on a failed transition calculation. An empty action list is a legitimate dead end.

## A runnable Python example

Build with `make upstream` or `make engine`. Save the following as `retry.py`, then run `python3 retry.py engine-upstream/target/release/goright-upstream` or `python3 retry.py engine/target/release/goright-engine` from the checkout root. This example uses Python booleans as states and compares delivery with and without weak fairness.

```python
import json
import subprocess
import sys

def node(op, name=""):
    return dict(op=op, name=name, left=0, right=0)

def query(fair):
    return dict(kind="ltl", root=1, fair=[dict(id=2, strong=False)] if fair else [])

def successors(done):
    if not done:
        yield "lose", False
        yield "deliver", True

states = [False]
ids = {False: 0}

def intern(state):
    if state not in ids:
        ids[state] = len(states)
        states.append(state)
    return ids[state]

with subprocess.Popen([sys.argv[1]], text=True, stdin=subprocess.PIPE,
                      stdout=subprocess.PIPE) as engine:
    def send(obj):
        print(json.dumps(obj), file=engine.stdin, flush=True)

    send(dict(version="goright/1", mode="Terminal", initial=[0], limits={},
              nodes=[node("state", "done"), node("eventually"), node("step", "delivery")],
              queries=[query(False), query(True)]))
    while True:
        msg = json.loads(engine.stdout.readline())
        if "expand" not in msg:
            break
        done = states[msg["expand"]]
        actions = [dict(name=name, to=intern(target), truth=[2] if name == "deliver" else [])
                   for name, target in successors(done)]
        send(dict(truth=[0] if done else [], actions=actions))
    engine.stdin.close()
    if engine.wait() != 0:
        raise RuntimeError("checker failed")
    assert [x["verdict"] for x in msg["results"]] == ["Violated", "Verified"]
    assert msg["results"][0]["trace"]["cycle"][0]["action"] == "lose"
    print(msg["backend"], msg["results"])
```

## Wire contract

- The first object includes `version`, `mode` (`Terminal` or `Tlc`), `initial`, `limits`, `nodes` and `queries`. Omit unrestricted limits from the object. Limit keys are `states`, `edges`, `depth`, `product_nodes` and `product_edges`. The last two apply to the TL checker.
- Nodes are in postorder. Each contains `op`, `name`, `left` and `right`. Operands are zero-based indices of earlier nodes. Use zero for an unused operand. Unary operators use `left`. Node identity is the array index. The [Go constructors](go/formula.go) define operator spellings.
- Each query supplies `kind` (`invariant`, `reach`, `recover` or `ltl`), `root` and `fair`. A fairness entry references a step atom through `id` and chooses strong or weak fairness through `strong`. The [backend table](engine-upstream/README.md) specifies supported expressions.
- An engine request contains `version` and `expand`. Reply with a source `truth` array of true state-atom indices and an ordered `actions` array. Each action has a nonempty `name`, a `to` state ID and a `truth` array of true step-atom indices. Only the engine adds synthetic stutters.
- The final response includes `backend`, `version`, `results` in query order and, when exploration finished, `complete` graph statistics. A trace starts at `start` and contains `prefix` and `cycle` arrays of hops with `slot`, `action` and `to`. A synthetic stutter uses slot −1 and an empty label. Treat an error, abnormal process exit, missing result or `Inconclusive` as a failure to establish the claim.

## Choosing a representation

For Python, immutable tuples or frozen dataclasses with immutable fields make practical state keys. For C, copy or serialize the logical fields of each snapshot explicitly. Heap addresses, padding bytes and process-local handles rarely describe logical identity. A protocol with private mutable state can instead restart from a checkpoint and replay the input history, as in [the Raft worker](go/examples/raft/worker/main.go). Include all relevant queues, timers, fault choices and durable state. Control time and randomness through model inputs.

A reusable client also needs operator validation, process cleanup, resource bounds, typed error handling and trace replay. The small example above only exercises the transport and two queries.
