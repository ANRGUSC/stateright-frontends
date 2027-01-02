# Unified dispatch benchmark

**Keep the integration on the research branch.** Direct arithmetic checking helped the wide safe cases. Eagerly solving an already explored graph adds work. For the 1,024-choice injected fault, explicit search found the witness on the first layer and beat automatic dispatch.

## Language and platform coverage

All 198 process runs below matched the reference stdout within each workload. Three trials per mode were interleaved in a seeded order. Values are median wall milliseconds including startup, model construction, native workers, solver execution and replay. Some platform commands also compile or run a VM. Compare modes within one row. The workflows and startup costs differ across rows.

| Frontend or workload | Explicit | Auto | Forced Manyan |
|---|---:|---:|---:|
| Go | 5.64 | 7.74 | 36.43 |
| C | 3.98 | 4.19 | 26.03 |
| C++ | 5.57 | 5.06 | 23.33 |
| Java | 228.60 | 220.41 | 232.55 |
| Python | 58.77 | 53.64 | 68.44 |
| asyncio | 81.15 | 75.28 | 100.52 |
| JavaScript | 92.80 | 89.94 | 116.95 |
| TypeScript | 80.34 | 77.00 | 113.59 |
| Blood | 4.39 | 4.02 | 15.60 |
| Rattle | 716.42 | 757.70 | 625.40 |
| Quint | 870.43 | 929.47 | 820.54 |
| Solidity | 1,617.02 | 1,798.79 | 1,863.07 |
| Soroban | 261.00 | 222.97 | 341.44 |
| Aptos | 149.69 | 149.19 | 176.93 |
| Sui | 9,448.49 | 9,432.97 | 9,567.72 |
| TLA+ | 40.00 | 40.22 | 40.88 |
| wide | 73.80 | 77.61 | 93.87 |
| wide-Quint | 1,031.50 | 798.28 | 889.79 |
| wide-TLA+ | 39.01 | 61.19 | 64.08 |

The first 16 rows cover the existing client examples, including separate runs for JavaScript, TypeScript and asyncio. Small graphs stayed explicit in auto. Every forced Manyan trial recorded Manyan as the backend. These timings include noise from shared-host load, VM warmup and toolchain caching. Differences among small runs do not establish a speedup.

The three wide cases add a 512-way Python callback model with a late violation and matching wide Quint and TLA+ specifications. Each also ran forced Z3, auto capped at one CPU, and auto with 1 MiB of reported headroom. The low-memory setting tests admission policy and does not impose an OS memory limit. With a single CPU Spock proved all nine safe checks. The Python faults fell back to Manyan and replayed via the original slot 511. With unconstrained auto the bounded worker may win first.

## Direct arithmetic requests

The second benchmark sends expressions directly to the engine. The model updates an accumulator modulo N and a separate field containing twice its value. The mutant corrupts the second field on the last possible input. Five repetitions per row and mode, depth three, median end-to-end milliseconds. Of 180 runs, 90 reproduced violations, 79 returned bounded success and 11 produced induction proofs. Independent Python evaluation confirmed every returned counterexample.

| Choices | Case | Auto | BFS | Manyan | Z3 | One CPU | Low memory |
|---:|---|---:|---:|---:|---:|---:|---:|
| 16 | safe | 2.02 | 1.51 | 7.49 | 15.26 | 1.68 | 1.61 |
| 16 | fault | 1.78 | 2.35 | 7.89 | 98.83 | 2.29 | 2.06 |
| 512 | safe | 9.54 | 28.72 | 6.56 | 16.14 | 10.26 | 8.13 |
| 512 | fault | 9.09 | 1.95 | 7.08 | 96.34 | 14.52 | 6.75 |
| 1024 | safe | 9.28 | 100.72 | 9.06 | 15.54 | 12.38 | 9.19 |
| 1024 | fault | 8.98 | 1.97 | 6.16 | 111.50 | 15.13 | 5.66 |

At 1,024 choices, four automatic safe checks finished with Manyan and one with Spock. Sequential Spock proved all ten eligible safe requests across 512 and 1,024 choices. A race may sacrifice proof strength for latency. These are measurements of a restricted arithmetic model, not source-to-source verification of an entire program.

## Final-build confirmation

After adapting the existing binary decoder to Rust 1.100 Clippy and tightening zero-depth arithmetic validation, a further 66 frontend runs (one repetition per mode) matched the references. Another 180 arithmetic runs yielded 90 replayed faults, 78 bounded successes and 12 proofs. For 1,024 choices the final-build median was 8.85 ms auto versus 89.18 ms BFS on the safe case, and 8.30 ms auto versus 1.75 ms BFS on the injected bug. The direction of both effects held across runs.

## Reproduction

This Linux run used Rust 1.100.1, Manyan 0.40.2, Z3 5.5.0 and native Spock 0.22.0. The TLA+ build used optimization level 1 with LTO disabled and 16 codegen units after the default fat-LTO build exhausted memory. The frontend engine used the release profile. Some timed trials overlapped other builds. The tables are exploratory, with no statistical significance assumed.

Build the channel programs as in the Makefile, including Blood 0.0.28, and compile javascript/retry.ts. Use the guarded Rattle worker with [rattlec](https://github.com/ANRGUSC/rattlec/tree/ef9a3c67d6da5f73517715df1ac9d60f8fe9db5c). Install the EVM dependencies, build the Soroban native debug worker, and install Aptos 9.7.0 and Sui 1.86.1. Quint was tested from [its separate branch snapshot](https://github.com/ANRGUSC/stateright-frontends/tree/7f2c9d373f489497d7d5913094ec3d2411f03f53/quint). If absent, use that snapshot's quint directory and run npm ci there. This branch does not merge those sources. Set the solver variables in the [setup guide](symbolic.md).

```sh
export PATH="$PWD/engine/target/release:$PWD/engine-upstream/target/release:$PWD/tla/target/release:$PATH"
export PYTHONPATH="$PWD/python" RATTLE_COMPILER=guarded
python3 tests/symbolic/regression.py
python3 tests/symbolic/matrix.py > frontend-trials.csv
python3 tests/symbolic/arithmetic.py > arithmetic-trials.csv
SR_SYMBOLIC=manyan python3 tests/conformance.py
SR_SYMBOLIC=manyan python3 tests/conformance.py --blood
```

Pass one or more client names to matrix.py to run a subset. The standard conformance checks covered 1,092 verdicts and rejected 70 invalid peer responses. Additional checks covered finite cutoffs, missing solvers, false solver success, multiple roots, replay, malformed arithmetic, and temporal fallback. The direct and graph paths have distinct assurance boundaries. See the [translation description](symbolic.md).
