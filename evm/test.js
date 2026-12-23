import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { singleWordModel } from "./frontend.js";

const source = readFileSync(new URL("./Counter.sol", import.meta.url), "utf8");
const actions = ["increment()", "reset()"];
const counter = await singleWordModel(source, "Counter", actions);

test("all rows, including repeated reads and both self-loops", async () => {
  assert.deepEqual(counter.initial, [0n]);
  for (const [state, next] of [
    [0n, 1n],
    [1n, 2n],
    [2n, 2n],
    [0n, 1n],
  ]) {
    assert.deepEqual(await counter.next(state), [
      { action: actions[0], to: next },
      { action: actions[1], to: 0n },
    ]);
  }
});

test("replay checks a concrete cycle and rejects a changed target", async () => {
  const increment = (to) => ({ slot: 0, action: actions[0], to });
  const trace = {
    start: 0n,
    prefix: [increment(1n), increment(2n)],
    cycle: [increment(2n)],
  };
  await counter.replayAsync(trace);
  trace.prefix[0].to = 2n;
  await assert.rejects(counter.replayAsync(trace), /invalid target/);
});

test("execute initializers and fail on reverts", async () => {
  const model = await singleWordModel(
    "contract X { uint256 n = 2**200; function stop() external { revert(); } }",
    "X",
    ["stop()"],
  );
  assert.deepEqual(model.initial, [2n ** 200n]);
  await assert.rejects(model.next(model.initial[0]), /revert/);
});

test("reject malformed sources, incomplete snapshots and unknown calls", async () => {
  await assert.rejects(singleWordModel("?", "Counter", actions), /ParserError/);
  await assert.rejects(
    singleWordModel(
      source.replace("public count;", "public count; uint256 other;"),
      "Counter",
      actions,
    ),
    /one uint256/,
  );
  await assert.rejects(
    singleWordModel(source, "Counter", ["missing()"]),
    /invalid action/,
  );
});

test("equal observations preserve different future behavior", async () => {
  const { historyModel } = await import("./frontend.js");
  const model = await historyModel(`contract Pair {
    uint256 visible; uint256 hidden;
    function prepare() external { hidden = 7; }
    function copy() external { visible = hidden; }
  }`, "Pair", ["prepare()", "copy()"], 2);
  const [a, b] = await model.next(model.initial[0]);
  assert.deepEqual(a.to.words, b.to.words);
  assert.notEqual(model.key(a.to), model.key(b.to));
  const full = (await model.next(a.to))[1].to;
  assert.deepEqual(full.words, [7n]);
  assert.deepEqual((await model.next(b.to))[1].to.words, [0n]);
  assert.deepEqual(await model.next(full), []);
});
