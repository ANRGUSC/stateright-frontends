# Check bounded client histories

Use `tools/histories.py` when a client-visible result depends on how several operations overlap. Supply a complete `sr-evidence/1` recording from `stateright-both`, `stateright-engine`, or `stateright-upstream`, or a Property Scout `scout/1` graph. The exporter walks real actions and translates their labels to client events. It preserves different paths that arrive at the same state.

## A stale read after an acknowledged write

Run from the repository root with all three frontend executables and `stateright-history` on PATH. The following model records one history. Client 1 completes a write before client 2 begins a read. The read returns the old value.

```bash
PYTHONPATH=python SR_RECORD=read.json python3 - <<'PY'
import stateright as sr

events = ["put", "ack", "get", "old"]
def next_states(i):
    if i < len(events):
        yield events[i], i + 1
model = sr.Model([0], next_states)
model.check(sr.reachable("done", lambda i: i == len(events)), backend="both")
PY

cat >events.json <<'JSON'
{
  "kind": "register",
  "initial": 0,
  "actions": {
    "put": {"invoke": 1, "op": "write", "value": 7},
    "ack": {"return": 1},
    "get": {"invoke": 2, "op": "read"},
    "old": {"return": 2, "value": 0}
  }
}
JSON

python3 tools/histories.py read.json events.json --check stateright-history
```

Expect a violation and exit code 1. Moving `get` before `ack` allows the read to precede the write in a legal serialization. For a new recording set `SR_RECORD` to another file. With `--check` each stdout line includes the root, ordered replay steps with slots and targets, a depth-cut flag, the projected history, and the checker report. Finding indices refer to the history's operations in response order. Without `--check`, stdout is plain JSONL suitable for a later call to `stateright-history`. Check the exporter's own exit status before interpreting a saved stream.

## Mapping rules

- Use one exact label per event. Map internal steps to `null`. An unmapped action on a visited path is an error. Include client and observed payload in labels when the same action would otherwise have several meanings.
- Register and session calls have one outstanding operation per client. Invocations and responses use the same numeric ID. A write's value is on the invocation and a read's value is on the response. The interval is half-open, measured in zero-based action positions. Internal steps advance the clock. Use unsigned 64-bit integers for IDs and values.
- For `"kind": "session"`, values describe versions of a single object with distinct write versions above `initial`. The checker looks for read-your-writes and monotonic-read failures.
- For `"kind": "transactions"`, omit `initial`. Map each final transaction event to a summary such as `{"reads":{"x":1},"writes":{"y":2},"aborted":false}`. Include aborted writers. Version 0 denotes initial contents and each other version identifies a unique write per key. Reads precede writes in each transaction. The exporter does not infer the serialization order from completion time. Model each transaction as a single summary event only when all outcomes and versions are known.
- Pending register/session invocations skip the **whole path** and count as incomplete. Discarding only a pending write could manufacture a stale-read violation. A timeout whose outcome is unknown should leave that operation pending. Do not reuse that client ID until its response is known.

## Bounds and interpretation

`--max-depth` defaults to 64 actions per path. `--max-paths` defaults to 1,000 paths including empty and pending ones. Depth-first traversal stops at real dead ends or the depth limit and excludes synthetic stutters. A depth-limited prefix with no pending calls can still yield a history, but the run records incomplete coverage. No fairness assumptions filter paths. An empty projection is counted and skipped.

Counters on stderr record limits, skipped paths, reports with violations and inconclusive checker results. Exit 0 means the export finished with at least one nonempty history and, if requested, all emitted histories passed their selected checks. Exit 1 reports a violation, even if other paths were truncated. Exit 2 indicates incomplete coverage, invalid input or a checker error. Individual reports apply only to the supplied history. They cannot establish correctness of an omitted action, an inaccurate observation mapping or an unmodeled deployment.

Run `python3 tests/test_histories.py` with the executables on PATH to exercise recording, bounded traversal and all three kinds of history.
