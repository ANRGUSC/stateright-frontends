# Validation and new frontend checklist

All commands run from the repository root. The [CI workflow](../.github/workflows/ci.yml) installs compilers, runs `make ci`, builds packages, then runs the [installation smoke tests](install.sh) in a temporary directory. Run the latter with `mvn -f java/pom.xml install && bash tests/install.sh` after building both engines.

## Shared channel contract

[conformance.py](conformance.py) starts the real example from each language with four positional arguments. In order, supply a backend ID (`stateright` or `stateright-tl`), completion mode (`Terminal` or `Tlc`), positive packet count N, and state bound (zero disables). With no arguments, choose TL, Terminal, one packet and no bound.

Begin at zero. For every i from zero through N−1, emit loss to −i−1 then deliver to i+1. From a negative j emit retry to −j−1. N is terminal. Completion creates one stutter at N or one everywhere. Hence the exact reachable graph has 2N+1 states, shortest-path depth N and 3N+1 or 5N+1 completed edges. After the header `backend states edges depth`, print one `name verdict [reason]` line per query. Print zeros for unavailable stats and replay every returned trace before reporting success.

Let d mean i=N and a denote a real deliver step. Let e be d or its negation.

| Query | Semantics | Expected outcome without bounds |
|---|---|---|
| safe | Invariant −N ≤ i ≤ N | Verified |
| backoff | Can i be negative? | Witness |
| lossless | Invariant i ≥ 0 | Violated |
| live | F d | Violated |
| weak | F d with weak fairness on a | Violated |
| strong | F d with strong fairness on a | Verified under Terminal, Violated under Tlc |
| response | G(¬d → F d) | Violated |
| stable | F G d | Violated |
| recurs | G F d | Violated |
| first | X a | Violated on TL, unsupported upstream |
| until | ¬d U d | Violated on TL, unsupported upstream |
| operators | G(((e W d) ∧ (d R e)) → e) | Verified on TL, unsupported upstream |
| recover | AG EF d | Verified upstream, unsupported on TL |

The suite runs N=1 unrestricted and N=4 with limits 9 and 8. At 8, exploration must stop with a States reason on every query. The independent expectations catch common-mode errors that mere agreement between backends would miss. This yields 936 checks of individual verdicts including 216 direct pairs on shared supported queries with complete graphs. The harnesses need not choose identical counterexamples.

## Additional coverage

- `make compare` runs [GoRight's graph comparison](../go/compare_test.go) on 512 directed graphs under both completions and [the Raft comparison](../go/examples/raft/model_test.go) on three scenarios. It checks 10,240 and 18 paired verdicts, respectively, graph statistics and concrete replay. The Go suite separately checks the two-vertex graph oracle, cancellation, stuttering, property and key errors, graph limits and TL product limits.
- `make unit` runs language-specific parallel-edge, Unicode, custom key, multiple-initial-state, callback failure and replay regressions. The typed Node example must compile in strict mode. `make sanitize` instruments C and C++ tests with address and undefined-behavior sanitizers. Leak detection defaults to enabled. Environments that prohibit LeakSanitizer's process inspection can use `make sanitize DETECT_LEAKS=0`.
- `make conformance` also injects a fake checker via a temporary PATH, one process per failure. Wrong versions, unexpected backends, unknown expansions, invalid stats, wrong result counts, bad verdicts, illegal stutters, and early and late nonzero exits must all fail. The 54 fault injections cover all six harnesses. The suite feeds malformed formulas, reserved labels and invalid proposition IDs directly into both Rust backends and tests their watchdogs.
- `make benchmark` runs the validated channel workload and collects [timing and memory](../benchmarks/README.md). A performance run must satisfy the same verdict oracle.

## Adding a frontend

1. Create its own installable package, including a minimal example. Reuse [the native library](../c/stateright.h) if appropriate, or implement [goright/1](../PROTOCOL.md). No Rust compiler is needed on a host with the chosen checker installed.
2. Intern exact snapshots, compile formulas by identity, evaluate Boolean predicates, and distinguish errors from terminal states. Keep all queries in a single batch and isolate their fairness assumptions. Reject wrong versions, incompatible backends, malformed reports and failed processes.
3. Decode concrete traces and re-run each against the original harness. Reject the wrong initial state, action, slot, target, illegal stutter and an open cycle. Test duplicate labels and equal-but-distinct state objects.
4. Implement the channel contract above. Register the program in `PROGRAMS` and include its build in `make examples`. That adds it to both the comparison suite and benchmarks. Add package and toolchain setup, an installation smoke test, unit tests and the language guide.
