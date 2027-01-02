# React lifecycle experiments

These use the existing JavaScript client and the release Stateright-TL engine.
Run all commands below from `examples/react`, with the engines on PATH and
`npm ci` complete. The live tests run in CI through `npm test`.

## What branching time distinguishes

`node lifecycle/live.mjs` mounts React 19.3.1 in jsdom. Two selections can
leave two requests pending. In the buggy component, after clicking Ann and
then Bob, completing Ann's request next shows stale data, while completing
Bob's next shows current data. Both choices exist **at the same state**.
The fixed component ignores the old request. A third version lets the user
retry after the final response is stale or wait indefinitely. There is no
fairness assumption obliging the user to retry.

| Query | Buggy | Retry | Cleanup fix |
|---|---|---|---|
| CTL EF twoPending | true | true | true |
| CTL EF (twoPending ∧ EX stale ∧ EX fresh) | true | true | false |
| Invariant never stale | false | false | true |
| LTL FG fresh on all paths | false | false | true |
| CTL AG EF fresh | false | true | true |

Retry makes recovery possible from every state. Only the cleanup fix guarantees
convergence here. The CTL formulas use the client's CTL* interface. The retry
case retains full histories, with a self-loop for waiting. Fresh means the
displayed profile is nonempty and matches the selection.

The same script checks two keyed children, each mounted and removed once in
any legal order. It compares DOM presence and effect subscription counts
after each settled step with [a small reference model](subscriptions.mjs).
Each of four runs covers 19 history prefixes, including the empty one.
Both plain and StrictMode runs reach two mounted children. Omitting cleanup
breaks the subscription invariant and AG EF drained in both modes. StrictMode
already exposes the leak at mount through setup, cleanup and setup again.

## Differential runs

Use a dedicated writable checkout of
[React.tla](https://github.com/soasme/React.tla/tree/62988722bda31381fdb69499522362189080d025).
The run below used Node 24.24.0 and Manyan 0.40.2. Set MANYAN to the native
executable if it is outside PATH.

```sh
work=$(mktemp -d)
rt="$work/React.tla"
git clone https://github.com/soasme/React.tla.git "$rt"
git -C "$rt" checkout 62988722bda31381fdb69499522362189080d025
for v in 18.3.1 19.3.1; do
  (cd "$rt/tests/conformance/react-$v" && npm ci --ignore-scripts)
done
node lifecycle/store.mjs "$rt"
node lifecycle/capture.mjs "$rt" "$work/all.jsonl"
node lifecycle/compare.mjs "$rt" "$work/all.jsonl"
```

For a smoke test append `effects-tree fetch-race` to the capture command and
use `--partial` in place of the checkout argument to compare. For parallel
runs set SHARD to 1/3, 2/3 and 3/3 in separate captures with different output
paths, then pass all three files to compare. Check every capture exit status.

* **Store race.** The independent React 18 harness runs the upstream
  MissedUpdate and MissedUpdateFixed TLA+ examples with Manyan and compares
  their invariant verdicts with SRTL. The initial snapshot is 1 as in the
  spec. The store changes before mount, during a layout effect before passive
  subscription, or after subscription. Both checkers find a violation without
  a reread and verify the fix. This comparison concerns settled observations.
* **Full suite.** The capture adapter adds a log sink to a temporary copy of
  the pinned upstream runner. React.tla supplies the scenarios, the real React
  driver and the Manyan model driver. Its normalization includes renumbering
  IDs and excluding certain render/memo events during hydration recovery.
  SRTL builds a separate prefix tree for each case under a common root,
  checks completed trace inclusion in both directions, and checks AG EF
  commonEnd. Two deliberately mismatched trace sets test opposite directions.
  Full mode requires every expected case exactly once.

All 107 scenarios passed across 585 eligible combinations of version and
mode (plain development, StrictMode development, production). React 18.3.1
accounted for 264 cases and 19.3.1 for 321. The three shards passed 192/192,
201/201 and 192/192. There were 645 distinct logs counted within cases,
48 cases with multiple logs, and 26,516 SRTL prefix states including the
common root and completion markers. Coverage includes effect ordering,
refs, keys, batching, stale closures, timers, stores, Suspense, hydration,
transitions, error boundaries, portals, forms and Activity where supported.

Trace equality is bounded by the upstream scripts, task orders and settling
heuristics. The prefix graph describes recorded observations. It cannot
establish equivalence of hidden scheduler states. The live harness separately
explores choices between settled React commits.

## Optional Spock experiment

```sh
node lifecycle/bench.mjs
SPOCK=/absolute/path/to/native/spock node lifecycle/bench.mjs --spock
```

The benchmark checks one live subscription per mounted child and zero
otherwise. For N independent StrictMode children the explicit model has
3^N states. Spock proves the invariant by induction on a separately generated
model with phase bounds. Selecting an already removed slot stutters in Spock,
which preserves the reachable states for this safety check. Outside timing,
Spock also enumerates each size to check the state count. Both paths must
detect a two-child leak, and Spock must report a reachable failing step.

| Children | States | SRTL explicit (ms) | Spock prove (ms) |
|---:|---:|---:|---:|
| 2 | 9 | 3.60 | 7.48 |
| 4 | 81 | 3.67 | 9.39 |
| 6 | 729 | 9.36 | 13.38 |
| 8 | 6,561 | 64.42 | 23.01 |
| 10 | 59,049 | 592.36 | 28.73 |

[Raw wall times](timings.jsonl) in milliseconds, medians of five trials
alternating order on Linux x86-64, AMD EPYC 9V74. Each includes model
construction, child process startup and checking. Explicit includes JS
callbacks and graph generation. Native Spock 0.22.0 used one worker and
disabled the answer cache. No React rendering is timed. Results varied
between trials. The observed crossover depends on this representation,
solver launch cost and workload. Spock is an optional direct CLI experiment
for the abstract safety property. SRTL handles all CTL queries. The real
React comparison covers two children only.
