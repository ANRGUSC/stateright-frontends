import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { invariant, reachable } from "../javascript/index.js";
import { transactionModel } from "./transactions.js";
import { generate } from "./abi.js";
import { corpus } from "./corpus.js";

const encode = obj => JSON.stringify(obj, (_, v) =>
  typeof v === "bigint" ? { bigint: String(v) } : v, 2);
const load = file => JSON.parse(readFileSync(file, "utf8"), (_, v) =>
  typeof v?.bigint === "string" ? BigInt(v.bigint) : v);

async function run({ name, source, options }) {
  const model = await transactionModel(source, name, options);
  assert.ok(options.depth > 0, "expected positive depth");
  const actions = new Map(options.actions.map(a => [a.label, a]));

  const report = await model.check([
    invariant("sender nonces", s => Object.entries(s.users).every(([addr, u]) =>
      u.nonce === BigInt(Number(addr === options.deployer.toLowerCase()) +
        s.history.filter(label => actions.get(label).from.toLowerCase() === addr).length))),
    invariant("reverted calls emit no logs", s => !s.last?.reverted || !s.last.logs.length),
    reachable("successful transaction", s => s.history.length === options.depth && !s.last.reverted),
  ], { backend: "both" });
  const histories = report.complete.states;
  let expected = 1;
  for (let i = 0; i < options.depth; ++i) expected = 1 + expected * options.actions.length;
  assert.equal(histories, expected);
  assert.deepEqual(report.results.map(r => r.verdict), ["Verified", "Verified", "Witness"], name);
  const trace = report.results[2].trace;
  await model.replayAsync(trace, report.mode);
  return { histories, trace, mode: report.mode };
}

const [op, input, output, name, root] = process.argv.slice(2);
if (op === "init") {
  writeFileSync(output, encode(generate(input, name, root)));
} else if (op === "check") {
  const result = await run(load(input));
  writeFileSync(input + ".trace.json", encode(result));
  console.log(JSON.stringify({ histories: result.histories, backend: "both" }));
} else if (op === "replay") {
  const plan = load(input);
  const { trace, mode } = load(input + ".trace.json");
  assert.equal(trace.prefix.length, plan.options.depth, "incomplete witness");
  assert.equal(trace.cycle.length, 0);
  assert.equal(trace.prefix.at(-1).to.last.reverted, false);
  assert.equal(mode, "Terminal");
  const model = await transactionModel(plan.source, plan.name, plan.options);
  await model.replayAsync(trace, mode);
  console.log(JSON.stringify({ replayed: true, actions: trace.prefix.map(h => h.action) }));
} else if (op === "benchmark") {
  const base = fileURLToPath(new URL("./node_modules/", import.meta.url));
  const selected = corpus.filter(([id]) => !input || id.includes(input));
  assert.ok(selected.length, "no matching source");
  for (const [id, methods, endowment] of selected) {
    try {
      const defaults = generate(base + id + ".sol", undefined, base);
      const plan = methods || endowment
        ? generate(base + id + ".sol", undefined, base, { methods, endowment })
        : defaults;
      const { histories, trace } = await run(plan);
      console.log(JSON.stringify({ id, source: plan.source.entry, generated: true,
        generatedWithoutHints: true, methodSelection: methods ?? null,
        fundingWei: String(plan.options.endowment), fundingHint: endowment !== undefined, executedWithoutHints: plan === defaults,
        executed: true, replayed: true, histories, actions: plan.options.actions.length,
        witness: trace.prefix.map(h => h.action) }));
    } catch (error) {
      console.error(id, error.message);
      process.exitCode = 1;
    }
  }
} else {
  throw new Error("expected init INPUT PLAN [NAME [ROOT]], check PLAN, replay PLAN or benchmark");
}
