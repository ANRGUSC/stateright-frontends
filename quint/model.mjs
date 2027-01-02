import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { resolve } from "node:path";
import { Model, atom, step, weak, strong } from "../javascript/index.js";
import { evaluate, bool, display, unwrap } from "./runtime.mjs";

export function load(
  file,
  main,
  { init = "init", step: next = "step", choices = 100000 } = {},
) {
  const compiler = fileURLToPath(
    new URL("./node_modules/.bin/quint", import.meta.url),
  );
  const input = execFileSync(
    compiler,
    [
      "compile",
      resolve(file),
      "--init",
      init,
      "--step",
      next,
      ...(main ? ["--main", main] : []),
    ],
    { encoding: "utf8", maxBuffer: 64 * 1024 * 1024 },
  );
  const { modules, table } = JSON.parse(input, (key, x, ctx) =>
    key === "value" && typeof x === "number" ? BigInt(ctx.source) : x,
  );
  if (modules.length !== 1) throw Error("expected a single flattened module");
  const defs = new Map(),
    vars = new Map(),
    states = new WeakMap();
  for (const d of modules[0].declarations) {
    if (d.kind === "def") defs.set(d.name, d);
    else if (d.kind === "var") vars.set(d.name, d.id);
    else if (d.kind !== "typedef")
      throw Error("unsupported declaration: " + d.name);
  }
  function def(name) {
    if (!defs.has(name)) throw Error("unknown definition: " + name);
    return defs.get(name);
  }
  function expand(e, bindings, row, budget) {
    const read = (x) => evaluate(table, x, bindings);
    const { opcode: op, args } = e;
    const name = e.kind === "name" ? e.name : op;
    const d = defs.get(name);
    if (d?.qualifier === "action" && !bindings.has(table[e.id]?.id)) {
      const local = new Map(bindings);
      let body = d.expr;
      if (body.kind === "lambda") {
        if (body.params.length !== args?.length)
          throw Error("invalid action arguments");
        body.params.forEach((p, i) => local.set(p.id, read(args[i])));
        body = body.expr;
      }
      return expand(body, local, { ...row, path: [...row.path, name] }, budget);
    }
    if (op === "actionAny")
      return args.flatMap((x) => expand(x, bindings, row, budget));
    if (op === "actionAll")
      return args.reduce(
        (rs, x) => rs.flatMap((r) => expand(x, bindings, r, budget)),
        [row],
      );
    if (op === "ite")
      return expand(
        bool(read(args[0])) ? args[1] : args[2],
        bindings,
        row,
        budget,
      );
    if (e.kind === "let") {
      const { id, expr, qualifier } = e.opdef;
      const bind = (v) =>
        expand(e.expr, new Map(bindings).set(id, v), row, budget);
      if (qualifier !== "nondet") {
        if (expr.kind === "lambda" || qualifier === "action")
          throw Error("unsupported local operator");
        return bind(read(expr));
      }
      if (expr.opcode !== "oneOf") throw Error("expected oneOf");
      const set = read(expr.args[0]);
      const count = unwrap(set.cardinality());
      if (count > budget.left) throw Error("finite choice limit exceeded");
      budget.left -= count;
      // Stable slots even when equivalent sets have different insertion orders.
      return Array.from(set, (v) => [JSON.stringify(display(v)), v])
        .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
        .flatMap(([, v]) => bind(v));
    }
    if (op === "assign") {
      const key = args[0].name;
      if (!vars.has(key) || row.to.has(key))
        throw Error("invalid assignment: " + key);
      return [{ ...row, to: new Map(row.to).set(key, read(args[1])) }];
    }
    return bool(read(e)) ? [row] : [];
  }
  function rows(action, bindings) {
    const rs = expand(
      def(action).expr,
      bindings,
      { path: [], to: new Map() },
      { left: BigInt(choices) },
    );
    return rs.map(({ path, to }) => {
      const raw = new Map();
      const state = Object.fromEntries(
        [...vars].map(([key, id]) => {
          if (!to.has(key)) throw Error("missing assignment: " + key);
          raw.set(id, to.get(key));
          return [key, display(to.get(key))];
        }),
      );
      states.set(state, raw);
      return {
        action: (path.length > 1 ? path.slice(1) : path).join("/") || action,
        to: state,
      };
    });
  }
  const model = new Model(
    rows("q::init", new Map()).map((r) => r.to),
    (s) => rows("q::step", states.get(s)),
    (s) => JSON.stringify(s),
  );
  const test = (e) => (s) => bool(evaluate(table, e, states.get(s)));
  function formula(e) {
    if (e.kind === "name" && defs.get(e.name)?.qualifier === "temporal")
      return formula(def(e.name).expr);
    const { opcode: op, args } = e;
    if (["always", "eventually", "not", "next"].includes(op))
      return formula(args[0])[op]();
    if (["and", "or", "implies", "until", "leadsTo"].includes(op))
      return args.map(formula).reduce((a, b) => a[op](b));
    return atom("expr " + e.id, test(e));
  }
  function fair(name, isStrong) {
    if (def(name).qualifier !== "action" || name === next)
      throw Error("expected named subaction: " + name);
    return (isStrong ? strong : weak)(
      step(name, (_, a) => a.split("/").includes(name)),
    );
  }
  return {
    model,
    predicate: (name) => test(def(name).expr),
    temporal: (name) => formula(def(name).expr),
    fair,
  };
}
