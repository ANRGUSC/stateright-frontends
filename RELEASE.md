## Stateright Frontends 0.6.0

Write verification harnesses in Go, C, C++, Java, Python or JavaScript and TypeScript. Select Stateright-TL by default, original Stateright, or compare both in one run. The [Raft case study](https://anrgusc.github.io/stateright-frontends/raft.html) exercises two versions of etcd Raft.

**Upgrade the libraries and executables together.** The v0.6.0 libraries use the new `stateright/2` protocol, which v0.5.0 and older engines reject. The new engines still accept `stateright/1`, so v0.5.0 libraries keep working with them. The executables are `stateright-engine`, `stateright-upstream`, `stateright-both` and `stateright-history`. The library is distributed under BSD-3-Clause.

### What's new

- **Much faster checks.** Libraries now send states to the checker in blocks instead of one at a time. A million-state model takes 1 to 3 seconds instead of 29 to 56 on a two-core machine, with about 40 to 60% less memory. Models with more transitions per state gained about 5 to 9 times, and very small ones change little. See the [measurements](https://github.com/ANRGUSC/stateright-frontends/blob/v0.6.0/benchmarks/README.md#blocks-against-single-rows) and the [format](https://github.com/ANRGUSC/stateright-frontends/blob/v0.6.0/PROTOCOL.md#blocks-of-rows).
- **Fairness in CTL\* queries.** All six languages accept weak and strong fairness on CTL\* with Stateright-TL. You can ask whether the system can always reach a point after which progress is inevitable.
- **Deadline-ordered timers for asyncio.** `aio.check(scenario, timer_order="deadline")` uses an ideal clock for finite scenarios. See the [guide](https://github.com/ANRGUSC/stateright-frontends/blob/v0.6.0/docs/asyncio.md).
- **Smart contracts (experimental).** New frontends run local [Solidity](https://github.com/ANRGUSC/stateright-frontends/blob/v0.6.0/evm/README.md), [Soroban](https://github.com/ANRGUSC/stateright-frontends/blob/v0.6.0/soroban/README.md), [Aptos Move](https://github.com/ANRGUSC/stateright-frontends/blob/v0.6.0/move/README.md) and [Sui Move](https://github.com/ANRGUSC/stateright-frontends/blob/v0.6.0/sui/README.md) code over bounded histories. Run them from source. They are not in the release packages.

### Upgrading from v0.5.0

- Models for the six language libraries need no changes. Saved evidence keeps its format.
- **Some asyncio verdicts can change.** A child exception that nobody retrieves can now make the exception check `Inconclusive` at a deadlock or around a fair cycle. With `merge=True`, scenarios are refused when a `set.pop()` call is observed. Use the default tree search for them.
- A search may call your transition function for some states past the one where a limit stops it. Set `SR_BATCH=1` to avoid this if transitions are expensive.

[Browse the tutorials](https://anrgusc.github.io/stateright-frontends/) · [Replay a counterexample](https://anrgusc.github.io/stateright-frontends/explorer.html)

1. Download the engine ZIP matching your platform. Check the hash in SHA256SUMS, extract all four executables together and add that directory to PATH.
2. Choose a language package. The Python wheel and npm tarball install directly. Use the POM with the Java jar. Native bundles contain source and Makefiles. Go users can fetch the go/v0.6.0 module tag.
3. Extract the documentation ZIP and open site/index.html for the searchable guide, tested examples and interactive counterexamples.

[Installation](https://github.com/ANRGUSC/stateright-frontends/blob/v0.6.0/docs/install.md) · [Test coverage](https://github.com/ANRGUSC/stateright-frontends/blob/v0.6.0/tests/README.md) · [Measurements](https://github.com/ANRGUSC/stateright-frontends/blob/v0.6.0/benchmarks/README.md)

The full verification suite runs on Linux. Native distribution jobs exercise all six clients on a two-phase commit model with and without a recovery fault. Results apply to the declared model, bounds and fairness assumptions. The included protocol examples use bounded abstractions. The Raft experiment runs two real etcd Raft versions with an explicitly modeled controller.
