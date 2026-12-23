import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { invariant, reachable } from "../../javascript/index.js";
import { transactionModel } from "../transactions.js";

const source = readFileSync(new URL("./Settlement.sol", import.meta.url), "utf8");
const [a, b, c, d] = [1, 2, 3, 4].map(i => "0x" + String(i).repeat(40));
const accounts = { [a]: 20n, [b]: 20n, [c]: 20n, [d]: 20n };
const call = (label, from, method, args = [], value = 0n) => ({ label, from, method, args, value });
const read = (method, ...args) => ({ from: a, method, args });
const values = s => s.observations.map(BigInt);

// Independent, small reference accounts. Each prediction consumes labels only.
// A rejected operation leaves the predicted application state unchanged.
function reference(state, initial, apply, expected) {
  let ok = null;
  for (const [i, action] of state.history.entries()) ok = apply(initial, action, i + 1);
  const [words, funds, deltas = {}] = expected(initial);
  return (ok === null ? state.last === null : state.last.reverted === !ok) &&
    words.every((word, i) => BigInt(word) === BigInt(state.observations[i])) &&
    state.balance === BigInt(funds) &&
    Object.keys(accounts).every(user =>
      state.users[user].balance === accounts[user] + BigInt(deltas[user] ?? 0));
}

const escrow = {
  id: "escrow", name: "DeliveryEscrow", depth: 3,
  constructorArgs: [b], endowment: 6n,
  actions: [
    call("ship", b, "ship"), call("accept", a, "accept"),
    call("refund", a, "refund"), call("seller accept", b, "accept"),
  ],
  reads: [read("phase")],
  agrees: s => reference(s, { phase: 0 }, (x, action, step) => {
    if (action === "ship" && step < 3 && x.phase === 0) x.phase = 1;
    else if (action === "accept" && x.phase === 1) x.phase = 2;
    else if (action === "refund" && step >= 3 && x.phase === 0) x.phase = 3;
    else return false;
    return true;
  }, x => [[x.phase], x.phase < 2 ? 6 : 0,
    { [a]: x.phase === 3 ? 0 : -6, [b]: x.phase === 2 ? 6 : 0 }]),
  conserved: s => s.balance === 0n || s.balance === 6n,
  target: s => values(s)[0] === 2n,
  falseClaim: s => values(s)[0] !== 3n,
};

const token = {
  id: "token", name: "StoreCredit", depth: 3, constructorArgs: [5n],
  actions: [
    call("approve", a, "approve", [b, 3n]),
    call("redeem", b, "transferFrom", [a, c, 2n]),
    call("send", a, "transfer", [b, 4n]),
    call("return", b, "transfer", [a, 1n]),
  ],
  reads: [read("balanceOf", a), read("balanceOf", b), read("balanceOf", c), read("allowance", a, b)],
  agrees: s => reference(s, { buyer: 5, agent: 0, merchant: 0, limit: 0 }, (x, action) => {
    if (action === "approve") x.limit = 3;
    else if (action === "redeem" && x.limit >= 2 && x.buyer >= 2) {
      x.limit -= 2; x.buyer -= 2; x.merchant += 2;
    } else if (action === "send" && x.buyer >= 4) {
      x.buyer -= 4; x.agent += 4;
    } else if (action === "return" && x.agent > 0) {
      x.agent--; x.buyer++;
    } else return false;
    return true;
  }, x => [[x.buyer, x.agent, x.merchant, x.limit], 0]),
  conserved: s => values(s).slice(0, 3).reduce((x, y) => x + y) === 5n,
  target: s => values(s)[2] === 2n && values(s)[3] === 1n,
  falseClaim: s => values(s)[1] !== 3n,
};

const auction = {
  id: "auction", name: "TimedAuction", depth: 4,
  actions: [
    call("low", b, "bid", [], 2n), call("high", c, "bid", [], 4n),
    call("withdraw", b, "withdraw"), call("settle", a, "settle"),
  ],
  reads: [read("price"), read("leader"), read("settled"), read("refunds", b), read("refunds", c)],
  agrees: s => reference(s, { price: 0, refund: 0, done: false }, (x, action, step) => {
    if (action === "low" && step < 3 && !x.price) x.price = 2;
    else if (action === "high" && step < 3 && x.price < 4) {
      x.refund = x.price; x.price = 4;
    } else if (action === "withdraw" && x.refund) x.refund = 0;
    else if (action === "settle" && step >= 3 && !x.done) x.done = true;
    else return false;
    return true;
  }, x => [[x.price, x.price === 4 ? c : x.price === 2 ? b : 0, x.done, x.refund, 0],
    x.refund + (x.done ? 0 : x.price),
    { [a]: x.done ? x.price : 0, [b]: x.price === 2 ? -2 : -x.refund, [c]: x.price === 4 ? -4 : 0 }]),
  conserved: s => {
    const [price, , settled, first, second] = values(s);
    return s.balance === first + second + (settled ? 0n : price);
  },
  target: s => s.history.includes("low") && s.history.includes("withdraw") &&
    s.users[a].balance === 24n && s.users[b].balance === 20n && s.balance === 0n &&
    s.history[0] === "low",
  falseClaim: s => !values(s)[2] || s.balance === 0n,
};

const multisig = {
  id: "multisig", name: "JointPayout", depth: 3,
  endowment: 8n, constructorArgs: [b, c, d],
  actions: [
    ...[a, b, c, d].map((user, i) => call("approve" + i, user, "approve")),
    call("execute", d, "execute"),
  ],
  reads: [read("count"), read("paid"), ...[a, b, c, d].map(user => read("approved", user))],
  agrees: s => reference(s, { votes: new Set(), done: false }, (x, action) => {
    if (x.done) return false;
    if (action === "execute" && x.votes.size >= 2) x.done = true;
    else if (["approve0", "approve1", "approve2"].includes(action) && !x.votes.has(action))
      x.votes.add(action);
    else return false;
    return true;
  }, x => [[x.votes.size, x.done, ...[0, 1, 2, 3].map(i => x.votes.has("approve" + i))],
    x.done ? 0 : 8, { [a]: -8, [d]: x.done ? 8 : 0 }]),
  conserved: s => s.balance + s.users[d].balance === 28n,
  target: s => s.users[d].balance === 28n && values(s)[0] === 2n,
  falseClaim: s => values(s)[0] < 2n || values(s)[1] === 1n,
};

for (const spec of [escrow, token, auction, multisig]) {
  const model = await transactionModel(source, spec.name, { ...spec, accounts, deployer: a });
  const report = await model.check([
    invariant("reference outcomes", spec.agrees),
    invariant("accounting", s => spec.conserved(s) &&
      Object.values(s.users).reduce((sum, user) => sum + user.balance, s.balance) === 80n),
    reachable("completion", spec.target),
    invariant("negative control", spec.falseClaim),
  ], { backend: "both" });
  const n = spec.actions.length;
  assert.equal(report.complete.states, (n ** (spec.depth + 1) - 1) / (n - 1));
  assert.deepEqual(report.results.map(r => r.verdict),
    ["Verified", "Verified", "Witness", "Violated"], spec.id);
  for (const r of report.results.slice(2)) await model.replayAsync(r.trace, report.mode);
  console.log("APP evm", spec.id, report.complete.states);
}
