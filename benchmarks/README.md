# Time and memory

[linux.csv](linux.csv) contains a local reference run with 500 packets, 1,001 reachable states, 1,501 completed edges and three fresh processes per combination. The host was an x86-64 Debian 13 sandbox reporting an AMD EPYC 9V74. Toolchains were Rust 1.90 (release profile), Go 1.24.6, GCC/G++ 14.2 with -O2, OpenJDK 21, Python 3.12 and Node 24. The hosted CI run uploads its own CSV with two repetitions.

To change the workload on Linux with procfs, run the following from the root.

```sh
make examples
export PATH="$PWD/engine/target/release:$PWD/engine-upstream/target/release:$PATH"
python3 benchmarks/run.py --packets 500 --repeat 5 > results.csv
```

Each trial starts a new client, which launches one Rust executable, evaluates [the 13 channel queries](../tests/README.md) with Terminal completion, replays returned traces and exits. A wrong verdict, incomplete run, missing child observation or nonzero exit invalidates the trial. Build and package installation time are excluded.

- Wall time uses a monotonic clock around the process lifetime. The CSV reports the median in milliseconds. Startup, JIT, IPC, model code, verification and replay are all included. Kernel page caches can persist between trials.
- The sampler reads resident pages from Linux procfs for the harness and its direct child. It sums their simultaneous RSS, sleeps two milliseconds between scans and reports the highest observation over all trials in KiB. Shared pages can be double counted. Short peaks can be missed, and polling perturbs timing. Use an allocation profiler for exact allocation counts.
- The two checkers support different subsets of the batch, including different numbers of unsupported queries. These figures characterize a user-visible workload. They do not isolate algorithms or predict a speed ranking on other protocols. JavaScript and TypeScript use one runtime. The benchmark exercises it once per backend.
