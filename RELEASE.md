## Stateright Frontends 0.4.0

Write verification harnesses in Go, C, C++, Java, Python or JavaScript and TypeScript. Select Stateright-TL by default, original Stateright, or compare both in one run. The [Raft case study](https://anrgusc.github.io/stateright-frontends/raft.html) exercises two versions of etcd Raft.

**Upgrade the frontend and executables together.** This release uses the `stateright/1` protocol and the `stateright-engine`, `stateright-upstream`, `stateright-both`, and `stateright-history` executables. Frontends v0.3.0 also used `stateright/1`; pre-0.3.0 adapters and recordings are incompatible. Go users should use the `stateright` package name or an explicit import alias. The library is distributed under BSD-3-Clause.

### What's new

- The bundled TL backend is [Stateright-TL v0.4](https://github.com/ANRGUSC/stateright-tl/releases/tag/v0.4). It accepts nested CTL and CTL* over state predicates via the `ctlstar` query. Query-level fairness is not supported for CTL*. Original Stateright remains available for supported comparisons.
- Native ZIPs cover Linux, macOS, and Windows. CI executes the binaries extracted from each ZIP against a CTL* model with both passing and failing properties, plus invariant/LTL controls. The smoke test exercises the engine protocol, not a new CTL* API in every language wrapper.
- Includes the `stateright-history` companion checker and the third-party license notices for both engines.

[Browse the tutorials](https://anrgusc.github.io/stateright-frontends/) · [Replay a counterexample](https://anrgusc.github.io/stateright-frontends/explorer.html)

1. Download the engine ZIP matching your platform. Check the hash in SHA256SUMS, extract all four executables together and add that directory to PATH.
2. Choose a language package. The Python wheel and npm tarball install directly. Use the POM with the Java jar. Native bundles contain source and Makefiles. Go users can fetch the go/v0.4.0 module tag.
3. Extract the documentation ZIP and open site/index.html for the searchable guide, tested examples and interactive counterexamples.

[Installation](https://github.com/ANRGUSC/stateright-frontends/blob/v0.4.0/docs/install.md) · [Test coverage](https://github.com/ANRGUSC/stateright-frontends/blob/v0.4.0/tests/README.md) · [Measurements](https://github.com/ANRGUSC/stateright-frontends/blob/v0.4.0/benchmarks/README.md)

The full verification suite runs on Linux. Native distribution jobs exercise all six clients on a two-phase commit model with and without a recovery fault. Results apply to the declared model, bounds and fairness assumptions. The included protocol examples use bounded abstractions. The Raft experiment runs two real etcd Raft versions with an explicitly modeled controller.
