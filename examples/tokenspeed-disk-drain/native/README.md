# Implementation-level schedule exploration (fixed revision)

This extends the abstract pilot with measurements from the actual fixed
TokenSpeed Rust Holder. We use only local CPU fixtures, a temporary disk
file, loopback messaging, and a mock PageWriter. No live deployment,
external endpoints or RDMA hardware is involved.

## Reproduce

Prepare the exact clean checkout at
`6efc6e782a2ee7f674e49338a0da2849d0d861e7` following the upstream
CPU build prerequisites in [the main pilot](../README.md). Then, from the
Frontends root:

```bash
make engines
export PATH="$PWD/engine/target/release:$PWD/engine-upstream/target/release:$PATH"
export PYTHONPATH="$PWD/python"
python3 examples/tokenspeed-disk-drain/native/build.py /path/to/checkout --out native-binary.txt
python3 examples/tokenspeed-disk-drain/native/explore.py --binary "$(cat native-binary.txt)" --backend both
```

The build step refuses a dirty tracked checkout, wrong revision, unexpected
source digest, missing/duplicate instrumentation anchors, or existing
test module. It inserts exactly two test-only observation hooks and adds
one ignored test module. The file changes are local to the disposable
upstream checkout. The production build excludes the two hooks and module.
Run the five original PR regressions **before** installation of test hooks
(using the runner in the parent directory).

## What executes

The native test links the actual fixed TokenSpeed crate and enters
`Holder::enqueue`, `HolderState::run`, `Holder::cancel`,
`Holder::cancel_offer`, `Running` and `JobGuard` through ordinary
production control flow. A test-only gate in the existing subchunk
verifier seam holds a disk completion callback; a mock PageWriter can
hold the write retirement. The probes count actual terminal reply
attempts (after the already-replied guard) and JobGuard drop events while
the respective gate is held. The test also observes actual local reply
messages and the running registration. The application scheduler's
actual disk pin is not manipulated: cancel_offer's drained result and
job registration are the holder-side pin-release contract.

Two fixture classes:
- One real disk read completion held, no writing.
- One held write and a second held disk read completion, write depth one.

Each fixture explores both stop initiators, an optional-in-prefix but
eventually issued second control operation, one bounded reader retry
(after a reader cancel), and the permitted gate-release orderings.
No read/write release precedes the initial stop. The finite grammar
contains **26 + 101 = 127 prefixes, 9 + 36 = 45 complete schedules**.
Each distinct prefix starts a fresh native process and fixture. Actual
native observations are returned as a state in the Python frontend;
the hand-written grammar chooses only the next external action, not
the native state update. Prefixes remain in state identity: no hidden
native state is collapsed. Stateright-TL and upstream Stateright compare
the same graph, including terminal stutter. All grammar prefixes must
execute successfully and match the graph counts. Witnesses are replayed
and their native endpoints independently re-executed. An oracle setup
error or incompatible output fails the check; it is never counted as
a passing implementation schedule.

Checks include holder registration while the disk callback is held,
no early guard drop or positive drain indication, no terminal reply
while the mock writer is held, at-most-one terminal attempt, no
unexpected extra writes or reply types, bounded response and cancellation
ACK after write release, and final drainage after both gates release.
A 3-second per-check observation deadline is a test budget, not a
production latency claim. A completion timeout fails the acceptance
test and is not automatically labeled an implementation bug.

Reachability controls require an early observed reply with a held callback,
a retried cancel acknowledged during that drainage, and (in the dual
fixture) read release while the writer is still held. Logs of native
observations and engine verdicts are uploaded by CI.

## Limits

Exhaustive over this controlled, finite external schedule grammar,
not over all Rust thread instructions or OS, executor, transport or
memory-order interleavings. The verifier gate holds callback publication,
not physical disk media. It does not establish native DMA retirement.
The mock writer always returns successful retirement; failures, unknown
retirement, deadline expiry, broken executors, shutdown, multiple jobs,
real scheduler pin release and packet loss are outside this campaign.
There is no state-merging or claim of a formal refinement proof. The
native verdicts must come from an actual run; the grammar sizes above
are structural counts, not measurements of native executions. The original
five fixed-revision regression tests passed in the prior pilot CI.
