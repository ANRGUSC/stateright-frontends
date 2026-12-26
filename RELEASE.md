## Stateright Frontends 0.7.0

Write verification harnesses in Go, C, C++, Java, Python or JavaScript and TypeScript. Select Stateright-TL by default, original Stateright, or compare both in one run. The [Raft case study](https://anrgusc.github.io/stateright-frontends/raft.html) exercises two versions of etcd Raft.

The protocol is still `stateright/2`, so v0.6.0 libraries and engines work with the new ones. The executables are `stateright-engine`, `stateright-upstream`, `stateright-both` and `stateright-history`. The library is distributed under BSD-3-Clause.

### What's new

- **A verified checker for LTL and fairness.** The engine moves to the current [Stateright-TL](https://github.com/ANRGUSC/stateright-tl/tree/76d1be335c93623762902beef56d3dcf3889b50d). LTL queries run its serial checker, which is [proved correct in Lean](https://github.com/ANRGUSC/stateright-tl/blob/76d1be335c93623762902beef56d3dcf3889b50d/docs/temporal/verified.md) for the explored graph. The proof does not cover your model, the client, the protocol, the adapter, how the graph is explored, or CTL\*.
- **Faster temporal checks.** A workload of 13 queries on 10,001 states takes 0.05 seconds in Go instead of 1.4, with a quarter of the memory. Your gain depends on how much time your model takes. See the [measurements](https://github.com/ANRGUSC/stateright-frontends/blob/v0.7.0/benchmarks/README.md).
- **Current original Stateright for comparison.** The second engine uses revision [5cea78f](https://github.com/stateright/stateright/tree/5cea78f232c199244bf50dcc12b5f1c420b49060) and accepts any number of fairness classes per query instead of 16.
- **Packages tested as published.** Before a release, these exact files are installed on clean Linux, macOS and Windows machines, and all six languages are checked on both engines. See [the checks](https://github.com/ANRGUSC/stateright-frontends/blob/v0.7.0/tests/README.md#release-packages).

### Upgrading from v0.6.0

- Models need no changes. Saved evidence keeps its format.
- A counterexample can take a different path than before, and a product limit can stop a query at a different point.
- The TLA+ frontend, which runs from source, reports an evaluation error for a temporal property if one of its conditions is undefined in any reachable state. Before, some orders of the operands hid it.

[Browse the tutorials](https://anrgusc.github.io/stateright-frontends/) · [Replay a counterexample](https://anrgusc.github.io/stateright-frontends/explorer.html)

1. Download the engine ZIP matching your platform. Check the hash in SHA256SUMS, extract all four executables together and add that directory to PATH.
2. Choose a language package. The Python wheel and npm tarball install directly. Use the POM with the Java jar. Native bundles contain source and Makefiles. Go users can fetch the go/v0.7.0 module tag.
3. Extract the documentation ZIP and open site/index.html for the searchable guide, tested examples and interactive counterexamples.

[Installation](https://github.com/ANRGUSC/stateright-frontends/blob/v0.7.0/docs/install.md) · [Test coverage](https://github.com/ANRGUSC/stateright-frontends/blob/v0.7.0/tests/README.md) · [Measurements](https://github.com/ANRGUSC/stateright-frontends/blob/v0.7.0/benchmarks/README.md)

The full verification suite runs on Linux. Native distribution jobs exercise all six clients on a two-phase commit model with and without a recovery fault. Results apply to the declared model, bounds and fairness assumptions. The included protocol examples use bounded abstractions. The Raft experiment runs two real etcd Raft versions with an explicitly modeled controller.
