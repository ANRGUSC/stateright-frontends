# Prepare/vote fault model

From this directory, run the Rust tests and replay every witness and violation with the Python frontend. The driver has no third-party dependencies. Put a current `stateright-engine` on PATH or set `SR_ENGINE` to its absolute path.

```bash
bash test.sh
python3 check.py target/debug/prepare-vote --save graph.json
```

`graph.json` is a Property Scout `scout/1` graph. If using a custom Cargo target directory, replace `target` accordingly. The binary alone writes tab-separated state and action rows. Exploration exceeding 10,000 states fails before export.

## Executable model

One coordinator C sends Prepare to P, Q, R (packet indices 0, 1, 2). All eight willingness assignments are explored. Each peer's vote remains stable across retries. The network is an unordered multiset of messages. At most one fault can occur before the last report, chosen from the following.

- Lose or duplicate a Prepare, Vote or Decision packet. Duplicates can be delivered independently.
- Crash C or any participant. An offline node can discard inbound packets until a separate restart action. C loses collected votes before deciding. The started flag, participant preparation and all decisions survive.

When the queue drains and all nodes are online, one timeout can retransmit missing prepares or decisions. The harness assumes an observer knows which reports were received. The checkpoint, crash and retry policies are model assumptions. The driver does not test actual radio, flash, wall-clock or firmware behavior. Terminal stuttering is used. Completion relies on bounded faults and eventual restart in this finite graph.

| Run | States | Edges including stutters | Expected result |
|---|---:|---:|---|
| `--clean` | 273 | 544 | Safety, recovery and completion hold |
| Default | 4,465 | 12,512 | Same checks hold with one fault and one retry |
| `--no-retry` | 4,169 | 11,952 | A lost Prepare can make completion unreachable |
| `--flip-report` | 3,881 | 10,608 | An inconsistent report violates `G !hazard` |

`check.py` checks agreement, vote completeness, unanimity on commit, `AG EF done` recovery, `F done` completion and positive witnesses to both commit and abort. Handler unwinds and explicit plan/report mismatches enter a terminal `hazard` state with a diagnostic atom. This requires Rust's unwinding panic strategy. Unrelated driver failures abort the run. Both negative controls expect the documented violations.

## Check actual ESP-NOW handlers

The built-in reference and the [pinned ESP-NOW transition module](https://github.com/ANRGUSC/espnow-protocols-rust/blob/f54dda2aa9d5f9e83ceffd600c61083a43621aaf/protocols/two-phase-commit/src/transition.rs) produce the same table above. To use the latter, point Cargo at a trusted checkout of that revision. Cargo compiles the unmodified external source locally under its own license.

```bash
ESP_2PC=/absolute/path/to/espnow-protocols-rust/protocols/two-phase-commit/src/transition.rs bash test.sh
```

The adapter calls `State::fresh`, `on_timer`, frame constructors and `on_frame`. Its snapshot contains all five fields of that revision. Update the projection and revalidate the fault model when adapting to another protocol.
