# Symbolic dispatch in Stateright Frontends

This research branch pins [SRTL with unified dispatch](https://github.com/ANRGUSC/stateright-tl/tree/13ad42618801e919e03d64d2feddc182c7a2a3ce/integration/symbolic).
Build the TL engine from the repository root. The [solver setup guide](https://github.com/ANRGUSC/stateright-tl/blob/13ad42618801e919e03d64d2feddc182c7a2a3ce/README.md#symbolic-safety-checking-with-manyan)
covers building Manyan. Set `MANYAN`, `Z3` and `SPOCK` to absolute
native binary paths as available. The tested versions are 0.40.2, 5.5.0
and 0.22.0 respectively. The code uses the same Rust dispatcher as SRTL.

## Which path runs?

| Input | Behavior |
|---|---|
| Existing TL language client, including Quint through JavaScript | Explore using the original callback protocol. Translate eligible state safety and reachability queries. |
| TLA+ | Check the graph's fault predicate, which includes invariants. A state limit or temporal query selects graph exploration. The streaming safety-only path remains available by default. |
| Arithmetic request | Dispatch declarative updates before graph construction. Return the actual proof scope. |
| LTL, CTL*, fairness, recovery | Preserve the existing temporal algorithms. |
| Upstream Stateright or Sanguine-TL | No changes. |

The same executable handles protocols 1 and 2. No edits to host clients are
required. An asyncio client must select the TL backend to leave its built-in
checker. Use `--backend stateright-tl` on the Quint check command. For TLA+ try

```sh
cargo build --locked --release --manifest-path tla/Cargo.toml
SRTL_CPUS=1 tla/target/release/stateright-tla --max-states 600 tests/symbolic/Wide.tla
node quint/check.mjs tests/symbolic/wide.qnt --invariant safe --backend stateright-tl
```

The Quint command needs the separately developed Quint client. The benchmark
records its tested commit. The equivalent models have 514 reachable states.

## Choices and controls

- `SR_SYMBOLIC=auto` considers completed graphs with at least 512 outgoing
  slots in one row and a configured solver. Narrower graphs stay explicit.
- `off` keeps callback checking explicit. `audit` attempts the shared dispatcher
  even for narrow graphs. `bfs`, `manyan` and `z3` request one backend.
  A forced graph check can still fall back if unavailable or unsupported.
- SRTL can probe for short violations, use bounded search or try Spock induction
  at depth two or greater with at least 512 choices. For eligible cases, 48 MiB
  enables sequential induction. At least two CPUs and 96 MiB plus a configured
  bounded solver allow a race. `SRTL_CPUS` and `SRTL_MEMORY_MIB` lower those
  budgets. They are scheduling hints, not OS limits. Unknown memory skips induction.
- Set `SR_SYMBOLIC_REPORT` to a writable JSON Lines file to append the policy,
  winning backend, status and elapsed microseconds per eligible query. The timer
  excludes graph construction and canonical trace recovery. These diagnostics
  are separate from the wire protocol. A missing report can mean no eligible
  query, a cutoff, a disabled backend or an unwritable file.

## Translation boundary

[Shared adapter](../common/symbolic.rs). A row maps input slots to dense
successor IDs. The translator recognizes constant and affine runs, recursively
partitions irregular rows, and guards updates by state ID. A self-loop is the
default for states with only self-loops. Shorter rows repeat the final slot,
so padding introduces no new successor. This encoding preserves state
reachability, without claiming to preserve action fairness.

Only a closed graph with one root qualifies. The limits are 4,096 states,
4,096 choices, 1,048,576 padded pairs, a 96-unit expression budget and a
maximum shortest-path distance of 256. The adapter checks every predicate
and every translated transition including padding. It computes the maximum
shortest-path distance independently by BFS. Checking through this depth
covers every reachable state of this finite model. No incomplete graph is
eligible. Graph solver calls have a 500 ms budget per query.

Before accepting a hit the adapter maps indices back to original edge slots
and replays the path through the model. The client still receives its canonical
shortest trace. Inconclusive answers, failed translations and disagreement
with the independently evaluated state labels return to the native checker.
A protocol failure remains an error. This path cross-checks the same finite
graph and does not reduce its construction cost. A Spock proof concerns this
encoded graph, including any existing harness bounds.

## Direct arithmetic models

For a transition system whose semantics are already arithmetic, any language
can write one JSON line to `stateright-engine`. For example, this accumulator
adds one of 512 values modulo 512 at every step.

```sh
echo '{"version":"stateright/arithmetic-1","initial":[0],"choices":512,"next":[["mod",["add",["state",0],"input"],512]],"bad":["lt",511,["state",0]],"depth":3}' | stateright-engine
```

The expression grammar uses nonnegative integers, zero-based `["state",i]`,
`"input"` in updates, binary `add sub mul div mod lt eq`, and
`["if",condition,yes,no]`. Divisors are positive literals. Predicates treat
zero as false. Updates are simultaneous. Interval checks reject potential
underflow, overflow beyond signed 63-bit positive range, and invalid state
access. The parser allows 4,096 expression nodes. Depth is at most 256.
This request is a specification in its own right. It never certifies a
separate callback or program supplied alongside it.

Read `verdict` from the JSON reply. `proved` denotes induction on this model,
`safe_through` covers only the requested depth, `violation` includes replayed
inputs, and `unknown` is inconclusive. Malformed models fail the command.
The response includes the selection policy, backend and timing. The direct
budget is four seconds. `off` selects Rust BFS here. See the
[differential benchmark](../tests/symbolic/arithmetic.py) for independent
Python witness evaluation. Arbitrary program source is never translated by
assuming that host integers, memory operations or external effects behave
like this grammar.
