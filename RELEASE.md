## Stateright Frontends 0.2.0

Write verification harnesses in Go, C, C++, Java, Python or JavaScript and TypeScript. Select Stateright-TL by default, original Stateright, or compare both in one run. The merged GoRight library retains its mixed-version etcd Raft case study.

1. Download the engine ZIP matching your platform. Check the hash in SHA256SUMS, extract all three executables together and add that directory to PATH.
2. Choose a language package. The Python wheel and npm tarball install directly. Use the POM with the Java jar. Native bundles contain source and Makefiles. Go users can fetch the go/v0.2.0 module tag.
3. Extract the documentation ZIP and open site/index.html for the searchable guide, tested examples and interactive counterexamples.

[Installation](https://github.com/ANRGUSC/stateright-frontends/blob/v0.2.0/docs/install.md) · [Test coverage](https://github.com/ANRGUSC/stateright-frontends/blob/v0.2.0/tests/README.md) · [Measurements](https://github.com/ANRGUSC/stateright-frontends/blob/v0.2.0/benchmarks/README.md)

The full verification suite runs on Linux. Native distribution jobs exercise all six clients on a two-phase commit model with and without a recovery fault. Results apply to the declared model, bounds and fairness assumptions. The included protocol examples use bounded abstractions. The Raft experiment runs two real etcd Raft versions with an explicitly modeled controller.
