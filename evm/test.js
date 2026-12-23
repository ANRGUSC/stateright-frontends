import { fileURLToPath } from "node:url";
import { generate, harness } from "./abi.js";
import { alice, bob, contributions } from "./contributions.js";
import { transactionModel } from "./transactions.js";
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


test("two callers, dynamic calldata, logs and rollback with nonce progression", async () => {
  const model = await contributions();
  const [first, second] = await model.next(model.initial[0]);
  assert.deepEqual(first.to.observations.map(BigInt), [2n, 0n]);
  assert.deepEqual(second.to.observations.map(BigInt), [0n, 1n]);
  assert.equal(first.to.last.logs.length, 1);
  assert.equal(BigInt(first.to.last.logs[0][1][1]), BigInt(alice));
  assert.equal(BigInt(first.to.last.data), 2n);
  assert.ok(first.to.last.gas > 21000n);
  const [rejected, accepted] = await model.next(first.to);
  assert.equal(rejected.to.last.reverted, true);
  assert.deepEqual(rejected.to.last.logs, []);
  assert.deepEqual(rejected.to.observations, first.to.observations);
  assert.equal(rejected.to.balance, 2n);
  assert.deepEqual(rejected.to.users[alice], { balance: 8n, nonce: 3n });
  assert.deepEqual(accepted.to.users[bob], { balance: 9n, nonce: 1n });
  assert.deepEqual(accepted.to.observations.map(BigInt), [2n, 1n]);
  assert.equal(accepted.to.balance, 3n);
  assert.deepEqual(await model.next(accepted.to), []);
  const [other] = await model.next(second.to);
  assert.deepEqual(other.to.words, accepted.to.words);
  assert.notEqual(model.key(other.to), model.key(accepted.to));
});

test("transaction inputs, probe failures and VM errors stop exploration", async () => {
  const call = { from: alice, method: "go()", label: "call" };
  const model = options => transactionModel(
    "contract M { uint256 n; function go() external { n++; } }", "M", {
      accounts: { [alice]: 1n }, deployer: alice, depth: 1, actions: [call], ...options,
    });
  await assert.rejects(model({ actions: [call, call] }), /unique/);
  await assert.rejects(model({ actions: [{ ...call, from: bob }] }), /unknown sender/);
  await assert.rejects(model({ reads: [call] }), /observation failed/);
  const limited = await model({ actions: [{ ...call, gasLimit: 22000n }] });
  await assert.rejects(limited.next(limited.initial[0]), /out of gas/i);
});


test("generated callers, overloads, composite arguments and payable values", () => {
  const { options, omitted } = harness([
    "constructor(address owner, int32 initial) payable",
    "function post((bytes4,bool)[],uint8[2]) payable",
    "function post(address)",
    "function status() view returns (uint)",
    "function lookup(address) view returns (uint)",
  ]);
  assert.equal(options.endowment, 1n);
  const json = harness([
    { type: "constructor", inputs: [], stateMutability: "payable" },
    { type: "function", name: "run", inputs: [], outputs: [], stateMutability: "nonpayable" },
  ]);
  assert.equal(json.options.endowment, 1n);
  assert.deepEqual(options.constructorArgs, [options.deployer, "1"]);
  const composite = options.actions.find(a => a.method === "post((bytes4,bool)[],uint8[2])");
  assert.deepEqual(composite.args, [[["0x00000000", true]], ["1", "1"]]);
  assert.equal(composite.value, 1n);
  assert.equal(options.actions.length, 3);
  assert.notEqual(options.actions.at(-1).from, options.deployer);
  assert.equal(options.actions.at(-1).method, "post(address)");
  assert.deepEqual(options.reads.map(r => r.method), ["status()"]);
  assert.deepEqual(omitted, ["lookup(address)"]);
  assert.throws(() => harness(["function count() view returns (uint)"]), /non-view/);
  assert.throws(() => harness(["function set()"], { methods: ["missing()"] }), /matching/);
});

test("generated source bundles preserve imported code and re-execute deterministically", async () => {
  const root = fileURLToPath(new URL("./node_modules/", import.meta.url));
  const file = root + "@openzeppelin/contracts/utils/escrow/Escrow.sol";
  const plan = generate(file, "Escrow", root);
  assert.ok(Object.keys(plan.source.sources).length > 1);
  assert.deepEqual(generate(file, "Escrow", root), plan);
  const model = await transactionModel(structuredClone(plan.source), plan.name, plan.options);
  const edges = await model.next(model.initial[0]);
  assert.equal(edges[0].to.last.reverted, false);
  assert.equal(edges[0].to.balance, 1n);
  assert.deepEqual(await model.next(model.initial[0]), edges);
});
