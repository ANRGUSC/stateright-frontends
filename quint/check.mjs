import { fileURLToPath } from "node:url";
import { load } from "./model.mjs";
export { load };
import { parseArgs } from "node:util";
import {
  Model,
  invariant,
  reachable,
  alwaysReachable,
  atom,
  ltl,
  ctlStar,
} from "../javascript/index.js";

async function main() {
  const query = { type: "string", multiple: true };
  const { positionals, values: v } = parseArgs({
    allowPositionals: true,
    options: {
      ...Object.fromEntries(
        [
          "main",
          "init",
          "step",
          "mode",
          "choices",
          "edges",
          "depth",
          "product-nodes",
          "product-edges",
          "timeout",
        ].map((k) => [k, { type: "string" }]),
      ),
      constant: query,
      temporal: query,
      weak: query,
      strong: query,
      exists: query,
      forall: query,
      deadlock: { type: "boolean" },
      backend: { type: "string" },
      states: { type: "string", default: "100000" },
      invariant: query,
      reachable: query,
      recover: query,
      eventually: query,
    },
  });
  const states = Number(v.states);
  if (positionals.length !== 1 || !Number.isSafeInteger(states) || states < 1)
    throw Error(
      "usage: node check.mjs model.qnt --invariant NAME [--states N]",
    );
  const limits = { states };
  function number(k) {
    const n = Number(v[k]);
    if (!Number.isSafeInteger(n) || n < 1) throw Error("invalid --" + k);
    return n;
  }
  for (const k of ["edges", "depth", "product-nodes", "product-edges"])
    if (v[k] !== undefined) limits[k.replace("-", "_")] = number(k);
  const { model, predicate, temporal, fair } = load(positionals[0], v.main, {
    constants: v.constant,
    init: v.init,
    step: v.step,
    choices: v.choices === undefined ? undefined : number("choices"),
  });
  const fairness = [
    ...(v.weak ?? []).map((x) => fair(x, false)),
    ...(v.strong ?? []).map((x) => fair(x, true)),
  ];
  if (fairness.length && !(v.temporal || v.eventually || v.exists || v.forall))
    throw Error("fairness requires a temporal query");
  const props = [];
  for (const [kind, make] of Object.entries({
    invariant,
    reachable,
    recover: alwaysReachable,
    eventually: (label, f) =>
      ltl(label, atom(label, f).eventually(), ...fairness),
  }))
    for (const name of v[kind] ?? [])
      props.push(make(kind + " " + name, predicate(name)));
  for (const k of ["temporal", "exists", "forall"])
    for (const name of v[k] ?? []) {
      const f = temporal(name),
        label = k + " " + name;
      props.push(
        k === "temporal"
          ? ltl(label, f, ...fairness)
          : ctlStar(
              label,
              k === "exists" ? f.exists() : f.forAll(),
              ...fairness,
            ),
      );
    }
  if (v.deadlock)
    props.push(invariant("deadlock free", (s) => model.next(s).length > 0));
  const mode = v.mode ?? "Terminal";
  if (!props.length) throw Error("specify at least one query");
  const result = await model.check(props, {
    backend: v.backend,
    limits,
    mode,
    timeout: v.timeout === undefined ? 0 : number("timeout"),
  });
  for (const r of result.results) if (r.trace) model.replay(r.trace, mode);
  console.log(JSON.stringify(result, null, 2));
  if (result.results.some((r) => r.verdict === "Inconclusive"))
    process.exitCode = 2;
  else if (
    result.results.some((r) => ["Violated", "Unreachable"].includes(r.verdict))
  )
    process.exitCode = 1;
}

if (process.argv[1] === fileURLToPath(import.meta.url))
  main().catch((e) => {
    console.error(e.message);
    process.exitCode = 2;
  });
