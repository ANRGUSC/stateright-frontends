# Changelog

## 0.7.0

- Update the engine to the current [Stateright-TL](https://github.com/ANRGUSC/stateright-tl/tree/76d1be335c93623762902beef56d3dcf3889b50d). Serial LTL and fairness checks now run its [checker proved correct in Lean](https://github.com/ANRGUSC/stateright-tl/blob/76d1be335c93623762902beef56d3dcf3889b50d/docs/temporal/verified.md). The proof covers the decision on the explored graph. It does not cover your model, the client, the wire protocol, this adapter, or how Stateright-TL explores and tabulates the graph. CTL* and the other queries are outside it.
- Update the comparison engine to original Stateright [5cea78f](https://github.com/stateright/stateright/tree/5cea78f232c199244bf50dcc12b5f1c420b49060), the revision that Stateright-TL includes. It now accepts any number of fairness classes per query instead of 16.
- Check temporal properties much faster with Stateright-TL. The [13-query channel workload](benchmarks/README.md) with 10,001 states takes 0.05 seconds in Go instead of 1.4, with a quarter of the memory. Other models gain less when most of the time goes into the client.
- The protocol, the libraries and saved evidence are unchanged. A counterexample can take a different path, and product limits can stop a query at a different point.
- The TLA+ frontend now evaluates every condition of a temporal property in every state. A condition that is undefined in some reachable state is an evaluation error, wherever it stands in the formula. Before, some orders of the operands hid it.
- Install the published packages on clean Linux, macOS and Windows machines before each release and check all six languages on both engines. The clients of v0.6.0 and v0.5.0 are tested with the new engines too. On Linux, builds of one commit with the same toolchains now give identical packages. See [the checks](tests/README.md#release-packages).

## 0.6.0

- Send successor rows in binary blocks with the new [`stateright/2`](PROTOCOL.md#blocks-of-rows) protocol in all six libraries. A million-state model takes 1 to 3 seconds instead of 29 to 56, with about half the memory. [Denser models gain about 5 to 9 times](benchmarks/README.md#blocks-against-single-rows). **Upgrade libraries and engines together.** v0.5.0 and older engines reject the new libraries. New engines still accept `stateright/1` clients, and saved evidence keeps its format.
- Update the engine to the current [Stateright-TL](https://github.com/ANRGUSC/stateright-tl/tree/745fecb263f17a43e65a6902ce5256d5dda312f0). CTL* queries in all six languages now accept weak and strong fairness, which restricts every path quantifier. A violated universal claim may then include a fair path. Queries without fairness are unchanged.
- Speed up liveness checking in the TLA+ frontend, about twofold on two tlabench models, and build it with full optimization.
- Add experimental frontends for [Solidity](evm/README.md), [Soroban](soroban/README.md), [Aptos Move](move/README.md) and [Sui Move](sui/README.md). They run local contract code, with escrow, token, auction and multisig examples. They run from a source checkout.
- Add `timer_order="deadline"` to `stateright.aio`, which fires timers in deadline order on an ideal clock. It needs tree search. Arbitrary order stays the default.
- Correct several `stateright.aio` cases. A child exception that stays unretrieved at a deadlock or around a fair cycle now gives `Inconclusive`. Simultaneous timers or executor jobs of one task have separate progress obligations. Graph search (`merge=True`) distinguishes more hidden state and refuses observed `set.pop()` calls. See [the limits](docs/asyncio.md).

## 0.5.0

- Add `stateright.aio` to explore finite asyncio scenarios and check liveness with optional, assumption-dependent state merging. Common properties need no engine. See [the guide](docs/asyncio.md).
- Accept promise-returning transitions in the JavaScript and TypeScript client and add `Model.replayAsync`. An abort signal or timeout interrupts a pending transition during exploration and trace replay. Synchronous models and `replay` are unchanged.
- Add a [React example](examples/react/README.md) that finds a stale response in a mounted component and verifies the fix.
- Add an experimental [TLA+ frontend](tla/README.md) that checks `.tla` specifications with Stateright-TL, including CTL* queries under the specification's own fairness.

## 0.4.0

- Bundle the released Stateright-TL v0.4 backend with nested CTL and CTL* through the `ctlstar` engine query (state predicates only; no query-level fairness). Keep original Stateright as a separate backend.
- Include the `stateright-history` companion checker and verified third-party notices in the native distributions.
- Exercise nested CTL* pass/fail cases, invariants, and LTL against binaries extracted from the Linux, macOS, and Windows ZIPs.
- Test Java consumers with the release JAR and POM in a new Maven local repository. See [release notes](RELEASE.md) and [installation instructions](docs/install.md).

## 0.3.0

- Ship independently installable libraries and paired TL/original backends using the `stateright/1` protocol. See the [0.3.0 release](https://github.com/ANRGUSC/stateright-frontends/releases/tag/v0.3.0).
