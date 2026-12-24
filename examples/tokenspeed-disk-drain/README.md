# TokenSpeed disk-push cancellation pilot

This is a **source-grounded finite lifecycle abstraction**, not direct
model checking of TokenSpeed's production Rust code. The pilot accompanies
[TokenSpeed RFC #5117](https://github.com/lightseekorg/tokenspeed/issues/5117)
and assesses one previously fixed protocol issue, [PR #5063](https://github.com/lightseekorg/tokenspeed/pull/5063).
It makes no claim of a new TokenSpeed defect.

## Question

Can a cancelled or failed push reply promptly once writes have retired
without giving up the source-page pin while disk reads still drain?
Can a retry receive an acknowledgment during that interval? Is eventual
release possible, and under what scheduling assumptions is it inevitable?

The PR separates reader-facing write retirement from holder-side disk-read
drainage. An acknowledgment of the first does not mean the second has
finished. That distinction is the modeled safety and liveness boundary.

## Reproduction

From a Stateright-Frontends checkout with its two matching checker
executables and comparison executable on PATH:

```sh
make engines
export PATH="$PWD/engine/target/release:$PWD/engine-upstream/target/release:$PATH"
export PYTHONPATH="$PWD/python"
python3 examples/tokenspeed-disk-drain/check.py --backend both --full
```

Omit `--full` for three small configurations; use `--show-traces` for
abstract action sequences. The driver rejects incomplete exploration,
unexpected verdicts and failed trace replays. The shared queries use both
original Stateright and Stateright-TL; TL alone checks the nested CTL*
and transition-atom queries. The included JSONL is a record from released
Frontends v0.6.0, not a golden output required of future versions. Release
engine archive SHA-256:
`1af23e1e092ff26b4645b96b99117f80df9d5c3a960370bdf5568cd5d3ee6cbc`.
It pins Stateright-TL revision `745fecb263f17a43e65a6902ce5256d5dda312f0`.
No GPU, RDMA, external service, or Rust application is used by this model.

## Results

Five configurations (one to three distinct chunks, capacity one to three,
write depth one); four variants per configuration. Across the 20 complete
graphs: **38,246 states, 167,795 edges, 380 query verdicts, 114 replayed
traces**. These totals sum distinct runs, not globally unique states or
unique production execution schedules. The combined engine agrees on
the shared queries; the two TL-specific queries are checked separately.
For the fixed abstraction:

| Chunks | Slot capacity | States | Edges |
|---:|---:|---:|---:|
| 1 | 1 | 149 | 486 |
| 2 | 1 | 275 | 912 |
| 2 | 2 | 967 | 3,854 |
| 3 | 2 | 2,471 | 10,125 |
| 3 | 3 | 6,289 | 29,439 |

| Check | Historical-rule model | Fixed-rule model | Delayed-reply mutation | Duplicate-reply mutation |
|---|---|---|---|---|
| Physical read retains registration and pin | Violated | Verified | Verified | Verified |
| Terminal reply after write retirement | Verified | Verified | Verified | Verified |
| Terminal reply at most once | Verified | Verified | Verified | Violated |
| Prompt reply and cancellation ACK without disk callback fairness | Verified | Verified | Violated | Verified |
| Recovery remains possible | Verified | Verified | Verified | Verified |
| Drain and release under worker/I/O fairness | Verified | Verified | Verified | Verified |
| Unconditional reply with no fairness (negative control) | Violated | Violated | Violated | Violated |

The legacy variant represents the published pre-fix lifecycle rule; the
other two mutations are synthetic controls, **not alleged upstream defects**.
In particular, withholding the reply until every read drains can retain
pins correctly and still fail the progress requirement when a callback
is delayed indefinitely. The CTL* check asks from each reachable state
where stopping and write retirement have occurred whether the reply
is inevitable under the worker fairness assumption. Existential recovery
alone cannot distinguish the delayed-reply variant. All five fixed
configurations reach a state with an early reply and a physically
outstanding read; all reach successful completion. Reachability checks
also exercise retry acknowledgment during drainage and, when capacity
allows, simultaneous outstanding reads and writes and ready-queue pressure.

## Source correspondence and limits

Exact source revisions:
- [Before PR](https://github.com/lightseekorg/tokenspeed/blob/e84f1678b7ffb0c844b9e9a43fe593409cbbc7f7/tokenspeed-engine/crates/ts-control/src/peer/push.rs)
- [PR head with regressions](https://github.com/lightseekorg/tokenspeed/blob/6efc6e782a2ee7f674e49338a0da2849d0d861e7/tokenspeed-engine/crates/ts-control/src/peer/push.rs)
- [Merged commit](https://github.com/lightseekorg/tokenspeed/commit/19a08947a7824d1f6de24e52f769e10585348a5a)

The manually authored transition relation uses these correspondences:

| Model notion | Upstream notion |
|---|---|
| tracked reads / ready / writes | HolderState::run local collections |
| physical outstanding read | executor callback not yet delivered |
| running registration | HolderState.running / JobGuard lifetime |
| early reply versus final removal | JobGuard::retire_writes / Drop |
| latest cancellation obligation | Running::cancel and retire_writes |
| source pinned until no registered job | cancel_offer and caller's release decision |

The abstraction models one job, one offer, finite work, and at most two
reader cancellations. A disk callback and consumption of its completion
are distinct. Successful, failed and unknown write retirement are explicit.
The pre-fix variant distinguishes discarded read *tracking* from physical
completion. The model deliberately allows arbitrary ordering among queued
completions (rather than enforcing the production FIFO channel). It combines
some production operations into atomic model actions; it is **not** a
certified refinement mapping or guaranteed overapproximation of the full
implementation. The slot bound is built into admission, not independently
verified against the production allocator. An acknowledgment is the
latest/coalesced request obligation, not a delivery guarantee for every
retransmitted datagram. Unknown status tracking is simplified.

The explicit idle edge permits indefinitely delayed scheduling. Weak
fairness for worker steps excludes continuous enabling without worker
progress; separate weak fairness for read and write callbacks and offer
release is needed for full drainage. Since chunks are finite and never
resubmitted, aggregate callback fairness suffices here. Early-reply and
ACK checks intentionally assume **no read fairness** once writes retire.
No time bound (e.g. 500 ms) follows from eventuality. The model excludes
broken-executor and shutdown exceptions, shared leases across jobs,
partial transport delivery, memory-ordering and actual I/O. In particular,
exceptional release cannot be declared safe without a separate executor
quiescence/ownership contract. The source uses special rules for those
cases, and the native tests include broken-executor termination.

## Implementation cross-check

The original PR includes five Rust regression tests for the relevant
lifecycle and reports they pass. To run those *unmodified* tests against
the exact PR head, prepare a clean checkout at the revision above with
the build prerequisites described in [upstream engine CI](https://github.com/lightseekorg/tokenspeed/blob/6efc6e782a2ee7f674e49338a0da2849d0d861e7/.github/workflows/tokenspeed-engine-test.yml), then run:

```sh
bash examples/tokenspeed-disk-drain/run-native-regressions.sh /path/to/tokenspeed
```

The runner refuses a mismatched or modified tracked checkout and rejects
zero-test successes. The accompanying CI has a native job for this
cross-check. No claim is made that the abstract traces have been replayed
against the Rust implementation; the native tests check selected scenarios
of the same contract. Initial local measurements did not run those Rust
tests (the environment did not have Rust installed).

A next implementation-level study should use the existing ReadCompletionGate
and mock PageWriter as scheduling seams; expose controllable read callback,
worker and write retirement operations; record the running map, reply
events and source-pin observations; explore bounded histories of real
calls, checking every selected schedule against a state oracle and
replaying the generated schedules deterministically. FIFO and exception
handling must be encoded from the implementation rather than inferred
from this model. Keep the upstream tests as an independent baseline.

## Native schedule exploration extension

See [native/README.md](native/README.md) for the next campaign: the
Python frontend uses actual executions of the pinned Rust Holder to
obtain state observations for 127 controlled schedule prefixes. Two
test-only probes observe reply and guard-drop events, without changing
production behavior. Native results are deliberately recorded separately
from the earlier abstract model matrix.
