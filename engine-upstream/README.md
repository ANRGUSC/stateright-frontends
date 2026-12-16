# Go models on upstream Stateright

The [upstream adapter](src/model.rs) implements `stateright::Model` against the unmodified [master revision 82a0b94](https://github.com/stateright/stateright/tree/82a0b9433b314999f80e02574ff8bef6229533e8). The Git revision matters because the crate's version field alone does not identify these APIs. This binary uses its own Cargo manifest and lockfile. Only the [wire definitions](../common/protocol.rs) are shared with the other adapter.

From the checkout root, run `make demo-upstream` to see the Raft example. Inspect the exact dependency with `cargo tree --locked --manifest-path engine-upstream/Cargo.toml --depth 1`. The Go package needs no Rust bindings, and the upstream repository needs no changes.

## What upstream checks

Here `p` and `q` are state atoms or Boolean combinations of them. Temporal expressions are passed to `sr.LTL`. A formula outside this table yields `Inconclusive` with a reason. Only the TL adapter handles unrestricted LTL.

| Go query or expression | Native Stateright property |
|---|---|
| `sr.Invariant` | `always` |
| `sr.Reachable` | `sometimes` |
| `sr.AlwaysReachable` | `always_reachable`, meaning CTL AG EF |
| `p.Eventually()` | `eventually(p)` |
| `p.LeadsTo(q)` or `p.Implies(q.Eventually()).Always()` | `leads_to(p, q)` |
| `p.Always()` | `leads_to(!p, false)`, preserving a repeating violation trace |
| `p.Eventually().Always()` | `leads_to(true, p)` |
| `p.Always().Eventually()` | `eventually(exit)` with an additional fairness class, explained below |

**Stabilization.** To refute `F G p` there must be a fair path on which `!p` occurs infinitely often. The adapter adds an exit edge to a fresh goal state at every original vertex. It introduces a weakly fair action class containing every exit and every original step whose source satisfies `!p`. An exit is always available, so the class is continuously enabled. A fair path avoiding the goal must therefore take steps from `!p` infinitely often. Conversely, any original fair path with infinitely many `!p` positions avoids the added goal and satisfies the new class. The original fairness predicates ignore the new exits. Only original steps appear in the resulting counterexample. The reported graph size excludes this helper state and its edges.

## What the adapter does

- Go interns states and supplies predicates on the source state and real transitions. The adapter collects reachable rows once, in discovery order, before starting upstream's BFS and liveness threads. The threads can then access immutable data concurrently.
- Each native action contains a source ID and outgoing slot. This preserves parallel transitions and lets an action-only upstream callback look up a Go predicate on the source, action and target. Synthetic stutters have no action labels and satisfy no user fairness class.
- Each supported query runs a separate native checker over the same cached graph. This isolates fairness assumptions between queries. Upstream takes function pointers, so the adapter supplies 16 indexed callbacks for independently selected classes. Exceeding that number returns `Inconclusive`.
- The state, edge and depth limits apply to the cached graph. Upstream does not construct an LTL product, so product limits only apply to Stateright-TL. A true invariant keeps BFS running through the entire graph. A mismatch between the native unique-state count and the expected number of Go IDs, including any helper, yields `Inconclusive`.
- Native `Path::loop_start` separates the finite prefix from the repeating cycle. The bridge asks Go to reproduce each distinct trace row and checks equality before returning it. An upstream `always_reachable` failure has a finite path ending in a state from which the goal is unreachable. Replay checks that path. Establishing unreachability still requires the checker.

## Reference experiment

`make compare` invokes both executables. [The small graph test](../go/compare_test.go) enumerates all 512 directed graphs on three labeled vertices with initial vertex 0, including self-loops. It runs ten queries under both stuttering modes. All **10,240 paired verdicts** agreed. The test rejects inconclusive results, mismatched graph statistics and traces that fail to replay. The comparison covers a finite set of inputs and formulas. It is not a proof of equivalence.

[The Raft test](../go/examples/raft/model_test.go) compares six shared queries for each scenario, including a witness that a mixed-version quorum can commit B. All **18 paired verdicts** agreed. Upstream also answered a separate question about recovery.

| Scenario | States | Edges | Every fair run stabilizes | Some route to completion remains from every state |
|---|---:|---:|---|---|
| Rolling | 494 | 987 | Verified | Verified |
| Overlapping stops | 506 | 1,011 | Violated | Violated |
| Corrupted migration | 494 | 987 | Verified | Verified |

In the overlap scenario, stop node 2 and restart it on the newer version. Stop node 1, elect node 2 and stop node 3 early. The controller has already lost every path to completion because the restart gate requires a write that one voter cannot commit alone. The response counterexample goes further, submitting B, sending two heartbeats and polling forever. The migration scenario still completes, even though the separate agreement invariant fails.

## Integration questions for maintainers

Would a small external example of a foreign-language `Model` be useful alongside the Rust examples? Two API details influence the design. A callback that could capture a class ID would remove the fixed array of fairness functions. A way to scope fairness by property would allow a single native checker run to cover more queries. The current bridge handles both constraints without patching Stateright.
