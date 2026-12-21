# Changelog

## Unreleased

- Add `stateright.aio` to check unmodified asyncio programs under every completion order, including liveness of programs that never terminate. Common properties need no engine. See [the guide](docs/asyncio.md).

## 0.4.0

- Bundle the released Stateright-TL v0.4 backend with nested CTL and CTL* through the `ctlstar` engine query (state predicates only; no query-level fairness). Keep original Stateright as a separate backend.
- Include the `stateright-history` companion checker and verified third-party notices in the native distributions.
- Exercise nested CTL* pass/fail cases, invariants, and LTL against binaries extracted from the Linux, macOS, and Windows ZIPs.
- Test Java consumers with the release JAR and POM in a new Maven local repository. See [release notes](RELEASE.md) and [installation instructions](docs/install.md).

## 0.3.0

- Ship independently installable libraries and paired TL/original backends using the `stateright/1` protocol. See the [0.3.0 release](https://github.com/ANRGUSC/stateright-frontends/releases/tag/v0.3.0).
