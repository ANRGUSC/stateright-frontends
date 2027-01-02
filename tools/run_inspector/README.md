# Model Check Run Inspector (experimental)

A read-only, local browser dashboard for understanding what a model-checking run
did, while it is running or after it finishes. It is deliberately separate from
the checker algorithms and the frontend wire protocol.

## Try it

Open [index.html](index.html) directly in a browser and choose **Example run**
for a clearly labeled illustrative model. Or open an existing
`sr-evidence/1` JSON file produced by `SR_RECORD` (including incomplete
recordings) or a `modelcheck-run/1` JSONL journal. No server is required for
offline inspection.

With the engines built from this branch (`make engines`), from the repository
root use two terminals. In the first:

```sh
python3 tools/run_inspector/serve.py run.jsonl
```

Open http://127.0.0.1:8765/. In the other:

```sh
export PATH="$PWD/engine/target/release:$PWD/engine-upstream/target/release:$PATH"
export PYTHONPATH="$PWD/python"
python3 tools/run_inspector/run.py --log run.jsonl --record evidence.json -- \
  python3 python/lab.py delivery stateright-tl 1
```

Use **fresh paths** for each run. The optional `--record` saves the existing
full graph and traces; omit it for lower overhead on large models. All
instrumented frontends inherit `SR_RUN_LOG`, so a prepared harness using another
language can be invoked the same way. Select `both` or `all` to compare checkers
with the appropriate executables installed. The two direct native adapters emit
graph progress and query events; the comparison coordinator additionally emits
dispatch and return events and each child report, including Sanguine-TL even
when that external binary is not instrumented. A standalone unmodified
Sanguine-TL can be inspected after a run using `SR_RECORD`; its internal live
progress requires a journal adapter. A native upstream Stateright Rust model
without the Frontends protocol likewise needs a producer; the viewer itself
does not depend on Stateright.

A command invocation should contain one model-checking batch. For multiple
experiments create separate files. The comparison children run sequentially
and use the same journal. We do not infer per-backend progress from aggregate
counts.

## Repository-to-model workflow

A model checker cannot automatically identify the contract or extract a faithful
model from an arbitrary repository. The agent, Property Scout, or other harness
producer should record its actual discoveries in the journal as they happen.

```sh
python3 tools/run_inspector/emit.py run.jsonl repository running \
  --data '{"repository":"my-protocol","revision":"<pinned commit>"}'
python3 tools/run_inspector/emit.py run.jsonl repository done \
  --data '{"repository":"my-protocol","revision":"<pinned commit>","selected_files":["protocol.py"]}'
python3 tools/run_inspector/emit.py run.jsonl harness done \
  --data '{"scope":"two replicas, one request","assumptions":["bounded retry count"],"omitted":["real network timing"]}'
SR_RUN_LOG="$PWD/run.jsonl" python3 my_harness.py
```

The UI displays absent stages as **Not recorded**. Do not mark a stage done
unless its work really finished. For a single invocation, run.py can also
record **supplied** repository/revision/harness descriptions and the process
exit code. It does not perform or certify source discovery. The engine receives
predicate names and formulas rather than source-code locations or user-facing
query names; richer contextual instrumentation remains future work.

## Usability research and decisions

- [TLA+ Toolbox: checking a model](https://tla.msr-inria.inria.fr/tlatoolbox/ci/doc/model/executing-tlc.html):
  tree-structured error-trace inspection and links to the corresponding model
  source. Borrow step navigation and changed observations; source links need
  harness-provided mapping.
- [ProB state-space visualization](https://prob.uni-duesseldorf.de/state-space-visualization/):
  distinguish starting/current/open states and violations, explore parts of the
  graph, and use projections. Borrow local neighborhoods and explicit
  unknown/unexpanded states rather than trying to lay out millions of nodes.
- [UPPAAL symbolic simulator](https://docs.uppaal.org/gui-reference/symbolic-simulator/):
  coordinated transition selection, variables, process state and traces. Borrow
  clickable next actions and the predicate changes accompanying a trace step.
- [iSpin](https://spinroot.com/spin/Man/3_SpinGUI.html): separates GUI from the
  checker executable and automates ordinary workflow steps. Borrow modular,
  explicit stage tracking without coupling to checker internals.
- [Upstream Stateright](https://github.com/stateright/stateright): already has an
  interactive Explorer. The inspector is complementary: live workflow,
  property logic, backend comparisons, evidence replay and external producers
  instead of replacing the existing Rust explorer.

The first screen uses plain English and results, not temporal syntax. Exact
formulas and fairness assumptions are always available. CTL is recognized
conservatively as a syntactic fragment of CTL*; not all equivalent CTL
expressions are recognized. Safety/liveness classifications are deliberately
limited to standard syntactic patterns; arbitrary temporal formulas can be
mixed and are labeled for review. Fairness is reported as an assumption on
each property, not counted as a property outcome.

## Journal contract: modelcheck-run/1

Each UTF-8 line is one JSON object:

```json
{"format":"modelcheck-run/1","time_ms":0,"backend":"my-engine","process":123,"stage":"check","status":"result","data":{"query_index":0,"result":{"verdict":"Verified"}}}
```

Stages: repository, harness, properties, explore, dispatch, check, evidence,
complete. Status: queued, running, done, result, inconclusive, error. Backend
is a stable identifier; distinct backend IDs appear independently. Process is
diagnostic metadata. For external producers:

- `properties/done`: `data.request` uses the existing Frontends request shape
  (mode, initial IDs, limits, AST nodes and ordered queries).
- `explore/running`: optional `received_rows`, `discovered_ids`, `preview_limit`,
  `per_row_action_limit`, `preview` list of rows with id, truth, actions,
  omitted_actions.
- `explore/done`: `stats` with states, edges, depth for a **completed** graph.
  `explore/inconclusive`: reason.
- `dispatch`: coordinator may give checkers (queued) or checker (running/done).
- `check/running` and `check/result`: zero-based query_index, optional result
  (verdict, reason, trace).
- `complete/done`: `data.report` with backend, optional complete graph stats,
  ordered results and optional comparison. An orchestrator may instead give
  exit_code; this does not imply a checker verdict.

The presentation schema deliberately does not require a particular engine
executable, language runtime or graph implementation. Use the documented
result and request vocabulary or add a separate translation adapter. All
telemetry is opt-in and presentation-only; the same protocol output and
verdicts must be obtained with or without the logger. A logger I/O failure
warns and disables logging; it does not change a verdict. An absent final
event is not a successful run.

## Scale, privacy and limits

The live journal samples the first 128 supplied rows with at most 24 real
actions per row and publishes throttled progress, exact counts only once
exploration completes. Batching may deliver rows beyond the used graph;
live counts are labeled received, not exact states. A preview may omit even
an existing target's row. Synthetic stutters are shown separately. The
focused graph draws at most eight distinct targets. The action list is capped
at 100 rows for in-browser performance. Full evidence is optional, accepted
up to 64 MiB in the browser, and can be browsed by state ID without creating
a huge DOM. Larger graphs require a future indexed/on-demand evidence adapter
for arbitrary state access. Traces longer than 200 hops are omitted from the
live journal, with their lengths recorded; open full evidence to inspect them.

The server binds only to localhost and exposes only the selected journal and
viewer (no directory traversal, upload, or command execution endpoints). The
file picker works locally. Predicate names, actions and user-provided
metadata can contain sensitive implementation information. Review before
sharing. Do not run untrusted repositories or harnesses.

A displayed verdict is the checker report, not independent certification.
For a complete evidence file use the existing `tools/inspect_trace.py` to
validate recorded traces, and replay the original harness. Even a fully
explored finite graph may omit behaviors of the real implementation.
A general CTL* failure may only include a failing initial state rather than
a branching proof explaining the entire violation. No runtime or build
dependencies are added to the checker.

## Tests

```sh
python3 tools/run_inspector/test_inspector.py
python3 tools/run_inspector/test_engine.py engine/target/release/stateright-engine engine-upstream/target/release/stateright-upstream
python3 -m pip install playwright
python3 -m playwright install chromium
python3 tools/run_inspector/test_browser.py
```

The dedicated GitHub workflow runs these on the review branch. The complete
native and frontend test suites remain separate.


## Laptop and cloud modes

The exact same HTML inspector is designed to be used in two ways.

- **Live on a laptop or a browser-capable cloud tool:** start `serve.py` on the
  local journal, then run the instrumented checker. The page updates as records
  arrive. A remote AI tool can expose this read-only localhost server through its
  own authenticated port-forwarding or embedded browser if supported; do not
  expose the unauthenticated server publicly.
- **Offline, including inside an AI tool:** the agent launches the checking
  command with `run.py --log run.jsonl --export inspector.html -- ...`.
  This creates the journal automatically and an independent HTML view when the
  process ends. It can be opened as an ordinary local page or previewed/attached
  in a cloud AI tool that supports HTML artifacts. No ZIP, checker, server,
  internet connection, or data-file picker is necessary in the exported view.
  For an already recorded run (or an in-progress snapshot), run
  `export.py --journal run.jsonl --record evidence.json -o inspector.html`;
  omit the optional full recording for large graphs. Use `--fragment` for an
  embeddable offline HTML fragment in an AI tool. The replay slider follows the
  actual order of logged events; a snapshot is not a live stream.

The agent should retain the journal, optional full graph, model context and
target revision. When asked to show the inspector, it should **preview the
self-contained HTML or fragment within the AI tool** if that tool supports
previewing interactive content; otherwise it can provide the HTML directly.
Do not require the user to download ZIP files. A live view within an AI tool
requires that tool's own trusted remote-browser/port-forwarding capability.

## Protocol meaning, frontend provenance and assumptions

**Model & assumptions is populated from engine evidence even without annotations.**
It shows initial IDs, completion mode, bounds, observed state/step predicates,
fairness per property and available state/transition rows. It never fabricates
source-level meaning if it was not supplied. Invariant, reachability, and
recoverability queries are displayed with their equivalent CTL formulas and
explicitly distinguished from actual CTL/CTL* query submissions. LTL and
CTL* formula trees are rendered on every property row. Weak/strong fairness
is shown separately, including its formal enabled/occurs condition.

For a source-aware analysis, supply a `model-context/1` file. See the
[annotated delivery example](delivery-context.json), based on the actual
Python lab harness and its prior recorded CI run. It includes:

- a title, plain-language protocol summary, model kind, source revision/path;
- frontend name, implementation language, and actual adapter;
- assumptions and exclusions, state IDs with explanatory labels, action names
  and meanings, predicate name/kind and definitions, and zero-based requirement
  indices with readable titles and meanings.

These fields are explanatory metadata **supplied by the harness producer**, not
computed or certified by the checker. The UI keeps the recorded state IDs,
action labels, truth values, formal queries and verdicts unchanged. The
repository/harness agent should supply context based on source it actually
inspected, distinguish handwritten models from executable code or extracted
models, and pin the exact revision. Use the existing orchestrator journal API
(`emit.py` with a harness event containing `model_context`) or run:

```sh
python3 tools/run_inspector/run.py --log delivery.jsonl --record delivery-evidence.json   --context tools/run_inspector/delivery-context.json --export delivery-inspector.html   -- python3 python/lab.py delivery both 1
```

`--frontend` and `--model-kind` are convenient shorter alternatives when a
full annotation is unavailable. Existing standalone `sr-evidence/1` recordings
lack this metadata; pass `--context` to the exporter if available. The UI labels
the context's provenance, and absence of context does not block the check.

### Internal Stateright-TL symbolic dispatch

The wrapper sets a fresh, run-specific `SR_SYMBOLIC_REPORT` path (override the
destination via `--symbolic-report`), tails complete diagnostic lines and
imports them into the same journal as `solver/result` events. The symbolic
research branch emits policy, selected backend, outcome and elapsed
microseconds: these can distinguish Manyan, Z3, Spock, Rust BFS or explicit
fallback. The Checking stage displays the records, including fallback reasons.
The diagnostic file is separate from the transport and may not record all
attempts or the query index. A missing report is marked as unavailable; it
never establishes that a solver ran. A native producer can provide
`data.query_index` for exact property attribution. Existing
`SR_SYMBOLIC_REPORT` entries without indices are shown at run level and
are not assigned speculatively to requirements.

The current branch still uses the existing pinned checker adapters. Actual
symbolic telemetry depends on the symbolic-capable adapter emitting it (the
separate symbolic research branch is not merged here). Direct native SRTL
invocations need the corresponding producer; the export and viewer are
backend-independent.
