import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { Model, invariant, atom, ctlStar } from "@anrgusc/stateright";

// A distinct root per test prevents sharing observations across modes.
// A separate end marker distinguishes completion from a proper prefix.
function traces(rows) {
  const node = () => ({ edges: new Map(), observed: false, allowed: false });
  const start = node();
  function child(parent, action) {
    if (!parent.edges.has(action)) parent.edges.set(action, node());
    return parent.edges.get(action);
  }
  for (const { name, version, mode, observed, allowed } of rows) {
    const root = child(start, [name, version, mode].join("/"));
    for (const [side, logs] of Object.entries({ observed, allowed })) {
      assert.ok(Array.isArray(logs) && logs.length);
      for (const log of logs) {
        let current = root;
        const events = JSON.parse(log);
        assert.ok(Array.isArray(events) && events.length);
        for (const event of events)
          current = child(current, JSON.stringify(event));
        child(current, "end")[side] = true;
      }
    }
  }
  return new Model([start], (s) =>
    Array.from(s.edges, ([action, to]) => ({ action, to })),
  );
}

const match = atom("common end", (s) => s.observed && s.allowed);
async function check(rows, expected) {
  const report = await traces(rows).check([
    invariant("React subset of model", (s) => !s.observed || s.allowed),
    invariant("model subset of React", (s) => !s.allowed || s.observed),
    ctlStar("AG EF common end", match.eventually().exists().always().forAll()),
  ]);
  for (const [i, r] of report.results.entries()) {
    if (r.verdict !== expected[i])
      console.error(
        r.name,
        r.trace?.prefix.map((h) => h.action),
      );
    assert.equal(r.verdict, expected[i]);
  }
  return report.complete.states;
}

// Reject both sorts of mismatch even if there is also a matching execution.
const a = '[{"e":"render"}]',
  b = '[{"e":"render"},{"e":"P+"}]';
await check(
  [{ observed: [a, b], allowed: [b] }],
  ["Violated", "Verified", "Violated"],
);
await check(
  [{ observed: [b], allowed: [a, b] }],
  ["Verified", "Violated", "Violated"],
);

const [checkout, ...files] = process.argv.slice(2);
const rows = files.flatMap((path) =>
  readFileSync(path, "utf8").trim().split("\n").map(JSON.parse),
);
assert.ok(rows.length);
const labels = rows.map((r) => [r.name, r.version, r.mode].join("/"));
assert.equal(new Set(labels).size, rows.length, "duplicate case");
if (checkout !== "--partial") {
  const base = join(checkout, "tests/conformance");
  const read = (path) => JSON.parse(readFileSync(join(base, path), "utf8"));
  const expected = [];
  for (const file of readdirSync(join(base, "scenarios"))) {
    const { versions } = read(join("scenarios", file));
    for (const v of read("versions.json").react) {
      if (versions && !versions.includes(parseInt(v))) continue;
      for (const m of ["strict", "plain", "prod"])
        expected.push([file.slice(0, -5), v, m].join("/"));
    }
  }
  assert.deepEqual(labels.sort(), expected.sort());
}
const states = await check(rows, ["Verified", "Verified", "Verified"]);
console.log({
  scenarios: new Set(rows.map((r) => r.name)).size,
  cases: rows.length,
  states,
  traces: rows.reduce((n, r) => n + r.observed.length, 0),
  branchingCases: rows.filter((r) => r.observed.length > 1).length,
});
