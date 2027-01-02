# Quint frontend

Check finite Quint specifications with the [JavaScript client](../javascript/).
Use Node 22+ (tested on 24) and put the two Rust checker executables on PATH
as described in the [root README](../README.md). From the checkout root run

```sh
cd quint
npm ci --ignore-scripts
node check.mjs channel.qnt --invariant safe --reachable done --recover done
node check.mjs channel.qnt --eventually done --weak deliver
node check.mjs channel.qnt --eventually done --strong deliver --backend both
npm test
```

The [channel](channel.qnt) has five states and seven transitions. Delivery is
possible from every state. On the loss/retry cycle delivery is enabled repeatedly
but never continuously. Weak fairness permits that cycle (exit 1). Strong
fairness excludes it (exit 0).

## Queries and options

Repeat flags to check multiple properties in one exploration. Name Boolean
state definitions for the first four queries and Quint temporal definitions
for the next three.

| Flag | Meaning |
|---|---|
| --invariant P | AG P |
| --reachable P | EF P |
| --recover P | AG EF P |
| --eventually P | LTL F P |
| --temporal F | LTL F, with F the supplied formula |
| --exists F | CTL* E(F) |
| --forall F | CTL* A(F) |
| --deadlock | Require an enabled transition at every reachable state before stuttering |

```sh
node check.mjs pool.qnt --invariant safe --temporal live
node check.mjs queue.qnt --init start --step advance --exists drains --forall drains
```

The [pool](pool.qnt) allocates resources using a set and a map. All eight
subsets are reachable. The [queue](queue.qnt) stores records in a list.
Some paths drain repeatedly, while others keep the queue nonempty.

- Select the module with `--main` (default filename stem) and entry actions
  with `--init` and `--step` (defaults init and step).
- `--backend stateright-tl` is the default. Use it for CTL*. Upstream
  `stateright` lacks CTL*, so `both` reports that comparison as inconclusive.
  `sanguine-tl` and `all` require the additional Sanguine installation.
- `--weak ACTION` and `--strong ACTION` apply to eventually, temporal, exists
  and forall queries only. They refer to named subactions on generated edges,
  across all parameter values. Use a distinct action name for finer granularity.
  These are client fairness assumptions, independent of Quint fair operators.
- `--mode Terminal` stutters at dead ends. `--mode Tlc` permits stuttering
  everywhere. Bound exploration with `--states` (default 100000), `--edges`,
  `--depth`, `--product-nodes`, `--product-edges` and checker `--timeout` in ms.
  `--choices` caps total oneOf alternatives per expansion (default 100000).
  Exceeding it fails the check. Large collection expressions can still be costly.
- JSON results include concrete traces replayed before output. Exit 0 means
  success, 1 a violation or unreachable target, 2 an inconclusive check or error.

## Custom CTL* and action predicates

From a JavaScript module in this directory, use the full client API.

```js
import { load } from "./model.mjs";
import { atom, ctlStar } from "../javascript/index.js";
const { model, predicate } = load("channel.qnt");
const done = atom("done", predicate("done"));
const recover = done.eventually().exists().always().forAll();
const report = await model.check([ctlStar("recover", recover)]);
for (const r of report.results) if (r.trace) model.replay(r.trace);
console.log(report);
```

## Semantics and limits

The pinned Quint compiler flattens and type checks the source. Its internal
runtime evaluates expressions, including parameterized functions, exact
integers, records, lists, sets, maps and quantifiers. The adapter enumerates
action calls, all, any, conditionals, local values and finite nondet oneOf
choices. Every successful branch must assign every variable once. The
[swap](swap.qnt) example illustrates simultaneous assignment. State keys
normalize unordered collections. Large integers appear as tagged decimal
strings. Trace slots disambiguate choices with the same action path.

Use a closed module with finite reachable values. Unbound constants, assumptions,
local action or lambda bindings in action position, action composition via then,
and general temporal expressions are outside this implementation. Use named
nullary temporal definitions built from Boolean state tests, not, and, or,
implies, always and eventually. Only requested properties are checked.
This frontend depends on internal APIs pinned to Quint 0.35.1. Revalidate
the adapter and replay tests before upgrading.
