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

const check = (...args) => run("channel.qnt", ...args);
function run(file, code, ...args) {
  const r = spawnSync(process.execPath, ["check.mjs", file, ...args], {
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

test("delivery is intermittently enabled", () => {
  for (const [flag, code, verdict] of [
    ["--weak", 1, "Violated"],
    ["--strong", 0, "Verified"],
  ])
    assert.equal(
      check(code, "--eventually", "done", flag, "deliver", "--backend", "both")
        .results[0].verdict,
      verdict,
    );
});
test("sets and maps merge equal states reached in different orders", () => {
  const r = run(
    "pool.qnt",
    0,
    "--temporal",
    "live",
    "--invariant",
    "safe",
    "--backend",
    "both",
  );
  assert.equal(r.complete.states, 8);
  assert.equal(r.complete.edges, 13);
  assert.deepEqual(
    r.results.map((x) => x.verdict),
    ["Verified", "Verified"],
  );
});
test("CTL* comparison reports missing upstream support", () => {
  const r = run("pool.qnt", 2, "--exists", "live", "--backend", "both");
  assert.equal(r.results[0].verdict, "Inconclusive");
  assert.match(r.results[0].reason, /Unsupported/);
});
test("lists of records, exact integers and branching time", () => {
  const r = run(
    "queue.qnt",
    1,
    "--init",
    "start",
    "--step",
    "advance",
    "--invariant",
    "safe",
    "--exists",
    "drains",
    "--forall",
    "drains",
  );
  assert.equal(r.complete.states, 7);
  assert.deepEqual(
    r.results.map((x) => x.verdict),
    ["Verified", "Verified", "Violated"],
  );
  assert.deepEqual(r.results[2].trace.start.count, { int: "9007199254740993" });
});
test("limits do not silently sample choices", () => {
  const { model } = load("pool.qnt", undefined, { choices: 2 });
  assert.throws(() => model.next(model.initial[0]), /choice limit/);
});
test("raw deadlocks remain visible with TLC stuttering", () => {
  assert.equal(
    check(1, "--deadlock", "--mode", "Tlc").results[0].verdict,
    "Violated",
  );
});

test("then and expect agree with Quint on a deterministic run", () => {
  const q = spawnSync(
    "node_modules/.bin/quint",
    ["test", "sequence.qnt", "--backend=typescript", "--match=check"],
    { encoding: "utf8" },
  );
  assert.equal(q.status, 0, q.stderr);
  assert.match(q.stdout, /1 passing/);
  const r = run(
    "sequence.qnt",
    0,
    "--invariant",
    "safe",
    "--temporal",
    "response",
    "--temporal",
    "progress",
  );
  assert.equal(r.complete.states, 2);
  assert.equal(r.complete.edges, 2);
});
test("repeat, local operators, branching and failed expectations", () => {
  function successors(step) {
    const { model } = load("sequence.qnt", undefined, { step });
    return model.next(model.initial[0]).map((r) => r.to.n);
  }
  assert.deepEqual(successors("indexed"), [3]);
  assert.deepEqual(successors("repeated"), [2]);
  assert.deepEqual(successors("local"), [2]);
  assert.deepEqual(successors("localValue"), [2]);
  assert.deepEqual(successors("branch"), [2, 1]);
  assert.throws(() => successors("wrong"), /expect condition failed/);
});
test("transition formulas distinguish synthetic stutters", () => {
  const args = ["legal", "changing", "update", "fairStep", "fairReset"].flatMap(
    (n) => ["--temporal", n],
  );
  assert.equal(run("sequence.qnt", 0, ...args).results.length, 5);
  const r = run("sequence.qnt", 1, "--mode", "Tlc", ...args);
  assert.deepEqual(
    r.results.map((x) => x.verdict),
    ["Verified", "Violated", "Violated", "Violated", "Violated"],
  );
});
test("native weak and strong fairness distinguish intermittent enablement", () => {
  const r = check(
    1,
    "--temporal",
    "weakDelivery",
    "--temporal",
    "strongDelivery",
  );
  assert.deepEqual(
    r.results.map((x) => x.verdict),
    ["Violated", "Verified"],
  );
});
test("constant assignments and assumptions", () => {
  assert.equal(
    run("limits.qnt", 0, "--constant", "N=3", "--invariant", "safe").complete
      .states,
    3,
  );
  assert.throws(
    () => load("limits.qnt", undefined, { constants: ["N=0"] }),
    /false assumption/,
  );
  assert.throws(() => load("limits.qnt"), /missing constant/);
});
