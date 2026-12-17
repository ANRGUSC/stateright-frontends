# Node.js and TypeScript

Install a [checker](../README.md#start-with-one-library). The ESM package targets Node 18+ and includes [declarations](index.d.ts) alongside a single runtime. From a consuming project, run `npm install /absolute/path/to/stateright-frontends/javascript`. The model checker runs in a subprocess, so this package requires Node.

From the repository root, try the [channel](channel.js). It uses loss and retry to distinguish weak and strong fairness. The [TypeScript example](retry.ts) uses an object snapshot and checks a two-state sender.

```sh
node javascript/channel.js stateright Terminal 4
node javascript/channel.js stateright-tl Tlc 4
cd javascript
npm test
npx --package typescript@5.9.3 tsc --strict --target ES2022 --module NodeNext --rootDir . --outDir build retry.ts
node build/retry.js
```

```js
import { Model, atom, step, ltl, weak } from "@anrgusc/stateright"

const m = new Model([0], s => s ? [] : [
  { action: "drop", to: 0 }, { action: "ack", to: 1 }
])
const ack = step("ack", (_, a) => a === "ack")
const done = atom("done", s => s === 1)
const report = await m.check([
  ltl("progress", done.eventually()),
  ltl("fair progress", done.eventually(), weak(ack))
], {backend: "stateright", timeout: 5000})
for (const r of report.results) {
  console.log(r.name, r.verdict, r.reason)
  if (r.trace) {
    m.replay(r.trace, report.mode)
    console.log(r.trace.cycle)
  }
}
```

`check` returns a Promise. Transition and predicate callbacks are synchronous. Each transition has an action string and a target. The optional third `Model` argument maps snapshots to stable keys. Map equality on objects is referential, so supply a canonical primitive key for newly allocated equivalent objects. Never mutate interned states.

Direct properties are `invariant`, `reachable` and `alwaysReachable`. Build LTL with `not`, `and`, `or`, `implies`, `next`, `always`, `eventually`, `until`, `weakUntil`, `release` and `leadsTo`. Add any number of `weak(step)` or `strong(step)` arguments to `ltl`, subject to the selected backend's limits.

Options include `backend`, `mode`, `engine`, a [limits object](../PROTOCOL.md#wire-contract), an AbortSignal in `signal` and a process `timeout` in milliseconds. Callbacks must terminate independently. Failed checks reject the Promise. Check `reason` on Inconclusive results. Traces contain concrete snapshots, so use JSON serialization only for states that round-trip through JSON.

## Compare the engines

The library defaults to Stateright-TL. Set `{backend: "both"}` to compare TL and original Stateright. Install all three executables for this mode. See the [capability table](../README.md#select-a-backend), the [eight example protocols](../docs/) and [recording and replay](../docs/replay.md).

## Branching paths

Import `ctlStar` and check `ctlStar("recoverable", done.eventually().exists().always().forAll())` with Stateright-TL. This asks whether a path to delivery exists from every reachable state. To require infinitely many visits to a state on one path, use `done.eventually().always().exists()`. CTL* accepts state atoms and explicit path quantifiers without fairness. Upstream reports `Inconclusive` for general CTL* queries. Use `alwaysReachable` for AG EF with both engines.
