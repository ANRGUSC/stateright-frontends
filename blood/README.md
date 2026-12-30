# Blood frontend (experimental)

Check an existing [Blood 0.0.28 verify model](https://github.com/anomalyco/blood/tree/v0.0.28/pkg/verify)
with Stateright-TL or original Stateright. The native [Blood package](stateright/package.blood)
runs the model, evaluates predicates and replays traces. One checker process
drives exploration for the whole batch over [stateright/2](../PROTOCOL.md).
It explores from the model's initial states each time. It does not import
an already explored `verify.Space` or modify Blood's built-in checker.

## Can a request still succeed?

In the [recovery test](examples/recovery_tests.blood), a request can succeed
immediately or enter retry. Both variants admit the infinite execution
`Start → Retry → Retry → …`. Neither can go directly from Retry to Ack.
Only the working version has the path `Retry → Repair → Ack`.

| Question | Repair works | Repair fails |
|---|---|---|
| Can any run reach Ack? | Witness | Witness |
| Must every run reach Ack, F Ack? | Violated | Violated |
| From every reachable state, is some path to Ack still open, AG EF Ack? | Verified | Violated |

Both engines return the path `Start → Retry` into the trap for the failing
recovery query. Even though Repair still leads back to Retry, neither state
can reach Ack. The test also checks the same formula with TL's general CTL*
evaluator. That evaluator can identify a failing initial state. Use the
direct `.Recover` query when you want a path into the trap.

## Run the examples

Use Linux x86-64, [Blood 0.0.28](https://github.com/anomalyco/blood/releases/tag/v0.0.28),
Clang 16+ and Git. Keep `blood` beside its extracted `std-store` and put it
on PATH. From the repository root, build the checkers with Rust 1.90 or use
the [prebuilt executables](https://github.com/ANRGUSC/stateright-frontends/releases/latest).
The tests use all three executables. A TL-only program needs just `stateright-engine`.

```sh
make engines
export PATH="$PWD/engine/target/release:$PWD/engine-upstream/target/release:$PATH"
cd blood
blood pkg fetch
blood test --frozen --engine native --show-output examples/recovery_tests.blood
blood run examples.channel.main -- stateright-tl Terminal 4 0
blood run examples.channel.main -- stateright Tlc 4 8
```

The [channel](examples/channel.blood) delivers four packets. The first run
has nine states, thirteen completed edges and depth four. Weak fairness
permits repeated loss because delivery is disabled during backoff. Strong
fairness rules it out in Terminal mode. The second run stops at eight states
and returns Inconclusive for every query.

## Use your own model

In a Blood workspace, copy the `stateright` directory into the workspace,
list it in `workspace.blood` and use the dependencies in
[examples/package.blood](examples/package.blood). Run `blood pkg lock`.
For a fetched package, set the `stateright` dependency's source to
`.Git { url: "https://github.com/ANRGUSC/stateright-frontends.git", path: "blood/stateright", rev: "<commit>" }`
with a full commit ID containing the package. Grant it `caps: [.Process]`.

Use an exact `verify.spec<M, S, A>`. Implement `verify.Model`,
`verify.Named` and `verify.Temporal` on the same model. With the types
from the recovery test, the whole recovery query inside a test is

```blood
let spec = verify.spec<Request, State, State>(Request { can_recover: true })
let p = stateright.plan<State, u8>()
let ack = p.atom("ack", .Ack)
p.query("can still acknowledge", .Recover, ack, [])
provide { std.sys.Host } {
    let r = p.check(spec, .{})?
    assert r.results[0].verdict == .Verified
}
```

- **State identity.** Use immutable, cloneable snapshots with exact `Eq`
  and `Hash`. Include everything that affects future behavior. Folded specs
  are excluded. Return actions in stable order. As in Blood, `step` returning
  `.None` disables an action. Never encode a simulation error this way.
- **Predicates.** Use `plan<P, K>()` with your `Temporal` predicate and law
  types. `atom` calls `holds`, `safe()` checks that `Model.check` returned no
  failures and `step` matches `Temporal.law` by equality. Give every real
  action a nonempty name. Parallel actions may share a name.
- **Step predicates.** The [general guide](../docs/guide.md) describes step
  predicates over the source, action and target. Here a step sees only the
  action, through the single optional value that `Temporal.law(model, action)`
  returns. It cannot inspect the source or target directly, and one transition
  cannot match two distinct law values. For example, a delivery cannot count
  toward both a per-sender and a per-link fairness class that use different
  law values. Each fairness assumption takes one step, so an `or` of steps
  cannot stand in for the wider class.
- **Properties.** Build [formulas](stateright/model.blood) within one plan.
  `check` fails if the plan was given a formula or fairness step from another.
  Register distinct names with `.Invariant`, `.Reach`, `.Recover`, `.Ltl`
  or `.CtlStar`. Supply properties and fairness explicitly. The client
  does not import `Temporal.properties` or `law_bit`. For example, pass
  `[stateright.strong(send)]` on the specific temporal query that needs it.
- **Options.** Choose `.TL` (default), `.Upstream` or `.Both` as the backend
  and `.Terminal` (default) or `.Tlc` as the mode. Zero leaves each bound
  unrestricted. Use `states`, `edges`, `depth`, `product_nodes`,
  `product_edges` and `timeout_ns`. The process timeout cannot interrupt a
  blocked model callback. Run trusted models and executables only.
- **Evidence.** Inspect each verdict and reason. An exhausted graph bound
  leaves `complete` absent. Unsupported formulas and product bounds can
  yield Inconclusive on a complete graph. Checks automatically replay
  every returned trace against the Blood model. Call
  `stateright.replay(spec, mode, trace)?` to replay again. Replay establishes
  a valid execution. The verdict concerns only the specified finite model,
  its completion mode and its fairness assumptions.

## Reproduce the checks

From the repository root, `make blood-test` builds both engines, checks and
lints the package, runs the native tests, checks the channel against the
[shared oracle](../tests/conformance.py) and installs the library in an
isolated consumer. The test driver requires Python 3.10+ and Make.
The compiled Blood client runs independently of Python. This experimental
package is separate from the six-client release and lesson suites.
