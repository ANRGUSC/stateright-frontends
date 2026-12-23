import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  invariant,
  reachable,
  atom,
  ltl,
  step,
  weak,
} from "../javascript/index.js";
import { singleWordModel } from "./frontend.js";

const counter = await singleWordModel(
  readFileSync(new URL("./Counter.sol", import.meta.url), "utf8"),
  "Counter",
  ["increment()", "reset()"],
);
const zero = atom("zero", (n) => n === 0n);
const reset = step("reset", (_, a) => a === "reset()");
const report = await counter.check(
  [
    invariant("bounded", (n) => n <= 2n),
    reachable("full", (n) => n === 2n),
    invariant("below capacity", (n) => n < 2n),
    ltl("returns to zero repeatedly", zero.eventually().always()),
    ltl("with fair reset", zero.eventually().always(), weak(reset)),
  ],
  { backend: process.argv[2] ?? "stateright-tl", limits: { states: 16 } },
);
console.log(report.backend, report.complete);
for (const { name, verdict, trace } of report.results) {
  console.log(name, verdict);
  if (trace) {
    await counter.replayAsync(trace, report.mode);
    console.dir(trace, { depth: null });
  }
}
const { states, edges, depth } = report.complete;
assert.deepEqual([states, edges, depth], [3, 6, 2]);
assert.deepEqual(
  report.results.map((r) => r.verdict),
  ["Verified", "Witness", "Violated", "Violated", "Verified"],
);
