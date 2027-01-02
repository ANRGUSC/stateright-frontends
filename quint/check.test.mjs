import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { load } from "./check.mjs";

test("finite choices and simultaneous updates", () => {
  const { model } = load("swap.qnt");
  assert.deepEqual(model.initial, [
    { x: 0, y: 2 },
    { x: 1, y: 2 },
  ]);
  for (const s of model.initial)
    assert.deepEqual(
      model.next(s).map((r) => r.to),
      [{ x: 2, y: s.x }],
    );
});

function check(code, ...args) {
  const r = spawnSync(process.execPath, ["check.mjs", "channel.qnt", ...args], {
    encoding: "utf8",
  });
  assert.equal(r.status, code, r.stderr);
  return JSON.parse(r.stdout);
}

test("recovery versus inevitable progress and replay", () => {
  const r = check(
    1,
    "--invariant",
    "safe",
    "--invariant",
    "lossless",
    "--reachable",
    "done",
    "--recover",
    "done",
    "--eventually",
    "done",
  );
  assert.equal(r.complete.states, 5);
  assert.equal(r.complete.edges, 7);
  assert.deepEqual(
    r.results.map((x) => x.verdict),
    ["Verified", "Violated", "Witness", "Verified", "Violated"],
  );
  assert.equal(r.results[1].trace.prefix[0].action, "lose");
  assert.ok(r.results[4].trace.cycle.length);
});
test("bounded exploration is inconclusive", () => {
  assert.equal(
    check(2, "--states", "1", "--invariant", "safe").results[0].verdict,
    "Inconclusive",
  );
});
