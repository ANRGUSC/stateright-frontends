import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { resolve } from "node:path";
import { parseArgs } from "node:util";
import {
  Model,
  invariant,
  reachable,
  alwaysReachable,
  atom,
  ltl,
} from "../javascript/index.js";

const operations = new Map(
  Object.entries({
    iadd: (a, b) => a + b,
    isub: (a, b) => a - b,
    imul: (a, b) => a * b,
    iuminus: (a) => -a,
    ilt: (a, b) => a < b,
    ilte: (a, b) => a <= b,
    igt: (a, b) => a > b,
    igte: (a, b) => a >= b,
    eq: (a, b) => a === b,
    neq: (a, b) => a !== b,
    not: (a) => !a,
    implies: (a, b) => !a || b,
    iff: (a, b) => a === b,
  }),
);

function scalar(x) {
  if (typeof x === "number" && !Number.isSafeInteger(x))
    throw Error("Quint integer outside safe range");
  if (!["boolean", "number", "string"].includes(typeof x))
    throw Error("expected scalar");
  return x;
}

function boolean(x) {
  if (typeof x !== "boolean") throw Error("expected Boolean predicate");
  return x;
}

export function load(file, main) {
  const compiler = fileURLToPath(
    new URL("./node_modules/.bin/quint", import.meta.url),
  );
  const input = execFileSync(
    compiler,
    ["compile", resolve(file), ...(main ? ["--main", main] : [])],
    { encoding: "utf8", maxBuffer: 64 * 1024 * 1024 },
  );
  const { modules } = JSON.parse(input);
  if (modules.length !== 1) throw Error("expected one flattened Quint module");
  const defs = new Map(),
    vars = new Set();
  for (const d of modules[0].declarations) {
    if (d.kind === "def") defs.set(d.name, d);
    else if (
      d.kind === "var" &&
      ["int", "bool", "str"].includes(d.typeAnnotation.kind)
    )
      vars.add(d.name);
    else throw Error("unsupported declaration: " + d.name);
  }

  function value(e, s, env) {
    if (["int", "bool", "str"].includes(e.kind)) return scalar(e.value);
    if (e.kind === "name") {
      if (env.has(e.name)) return env.get(e.name);
      if (Object.hasOwn(s, e.name)) return s[e.name];
      if (defs.has(e.name)) return value(defs.get(e.name).expr, s, new Map());
      throw Error("unbound name: " + e.name);
    }
    const { opcode: op, args } = e;
    const read = (x) => value(x, s, env);
    if (op === "ite") return read(args[0]) ? read(args[1]) : read(args[2]);
    if (op === "and") return args.every(read);
    if (op === "or") return args.some(read);
    if (operations.has(op))
      return scalar(operations.get(op)(...args.map(read)));
    throw Error("unsupported Quint expression: " + (op ?? e.kind));
  }

  // Each branch carries its own partial next state. All RHSs read the old state.
  function expand(e, s, row, env) {
    const { opcode: op, args } = e;
    const read = (x) => value(x, s, env);
    if (
      e.kind === "name" &&
      !env.has(e.name) &&
      defs.get(e.name)?.qualifier === "action"
    )
      return expand(
        defs.get(e.name).expr,
        s,
        { ...row, action: e.name },
        new Map(),
      );
    if (op === "actionAny") return args.flatMap((x) => expand(x, s, row, env));
    if (op === "actionAll")
      return args.reduce(
        (rows, x) => rows.flatMap((r) => expand(x, s, r, env)),
        [row],
      );
    if (op === "ite")
      return expand(read(args[0]) ? args[1] : args[2], s, row, env);
    if (e.kind === "let" && e.opdef.qualifier === "nondet") {
      const choice = e.opdef.expr;
      if (choice.opcode !== "oneOf" || choice.args[0].opcode !== "Set")
        throw Error("expected Set(...).oneOf()");
      return [...new Set(choice.args[0].args.map(read))].flatMap((x) =>
        expand(
          e.expr,
          s,
          {
            ...row,
            action: row.action + " " + e.opdef.name + "=" + JSON.stringify(x),
          },
          new Map(env).set(e.opdef.name, x),
        ),
      );
    }
    if (op === "assign") {
      const key = args[0].name;
      if (!vars.has(key) || Object.hasOwn(row.to, key))
        throw Error("invalid assignment: " + key);
      return [{ ...row, to: { ...row.to, [key]: read(args[1]) } }];
    }
    return boolean(read(e)) ? [row] : [];
  }

  function rows(action, s) {
    const result = expand(
      { kind: "name", name: action },
      s,
      { action, to: {} },
      new Map(),
    );
    for (const { to } of result)
      for (const v of vars)
        if (!Object.hasOwn(to, v)) throw Error("missing assignment: " + v);
    return result;
  }
  return {
    model: new Model(
      rows("q::init", {}).map((r) => r.to),
      (s) => rows("q::step", s),
      (s) => JSON.stringify([...vars].map((v) => s[v])),
    ),
    predicate(name) {
      if (!defs.has(name)) throw Error("unknown predicate: " + name);
      return (s) => boolean(value(defs.get(name).expr, s, new Map()));
    },
  };
}

async function main() {
  const query = { type: "string", multiple: true };
  const { positionals, values: v } = parseArgs({
    allowPositionals: true,
    options: {
      main: { type: "string" },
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
  const { model, predicate } = load(positionals[0], v.main);
  const props = [];
  for (const [kind, make] of Object.entries({
    invariant,
    reachable,
    recover: alwaysReachable,
    eventually: (label, f) => ltl(label, atom(label, f).eventually()),
  }))
    for (const name of v[kind] ?? [])
      props.push(make(kind + " " + name, predicate(name)));
  if (!props.length) throw Error("specify at least one query");
  const result = await model.check(props, {
    backend: v.backend,
    limits: { states },
  });
  for (const r of result.results) if (r.trace) model.replay(r.trace);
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
