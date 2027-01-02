import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { resolve } from "node:path";
import { Model, atom, step, weak, strong } from "../javascript/index.js";
import {
  evaluate,
  bool,
  display,
  unwrap,
  integer,
  equal,
  constant,
} from "./runtime.mjs";

export function load(
  file,
  main,
  { init = "init", step: next = "step", choices = 100000, constants = [] } = {},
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
  const supplied = new Map(),
    fixed = new Map(),
    assumptions = [];
  for (const arg of constants) {
    const i = arg.indexOf("="),
      name = arg.slice(0, i);
    if (i < 1 || supplied.has(name))
      throw Error("expected distinct NAME=VALUE constants");
    supplied.set(name, arg.slice(i + 1));
  }
  for (const d of modules[0].declarations) {
    if (d.kind === "def") defs.set(d.name, d);
    else if (d.kind === "var") vars.set(d.name, d.id);
    else if (d.kind === "const") {
      if (!supplied.has(d.name)) throw Error("missing constant: " + d.name);
      fixed.set(d.id, constant(d, supplied.get(d.name)));
      supplied.delete(d.name);
    } else if (d.kind === "assume") assumptions.push(d);
    else if (d.kind !== "typedef")
      throw Error("unsupported declaration: " + d.name);
  }
  if (supplied.size)
    throw Error("unknown constant: " + [...supplied.keys()].join(", "));
  for (const a of assumptions)
    if (!bool(evaluate(table, a.assumption, fixed)))
      throw Error("false assumption: " + a.name);
  function def(name) {
    if (!defs.has(name)) throw Error("unknown definition: " + name);
    return defs.get(name);
  }
  function shifted(bindings, row) {
    const result = new Map(bindings);
    for (const [key, id] of vars) {
      if (!row.to.has(key))
        throw Error("missing intermediate assignment: " + key);
      result.set(id, row.to.get(key));
    }
    return result;
  }

  function expand(e, bindings, row, budget) {
    const read = (x) => evaluate(table, x, bindings);
    const { opcode: op, args } = e;
    const name = e.kind === "name" ? e.name : op;
    const d = table[e.id] ?? defs.get(name);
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
    // Quint shifts registers between actions. A call of the model step
    // is one engine edge, even when the call has intermediate states.
    if (op === "then" || op === "expect") {
      const first = expand(args[0], bindings, row, budget);
      if (!first.length)
        throw Error(op + " cannot continue after a disabled action");
      return first.flatMap((r) => {
        const after = shifted(bindings, r);
        if (op === "then")
          return expand(
            args[1],
            after,
            { path: r.path, to: new Map() },
            budget,
          );
        if (!bool(evaluate(table, args[1], after)))
          throw Error("expect condition failed");
        return [r];
      });
    }
    if (op === "reps") {
      const n = read(args[0]).toInt(),
        body = args[1];
      if (body.kind !== "lambda" || body.params.length !== 1)
        throw Error("expected reps lambda");
      if (n > budget.left) throw Error("repetition limit exceeded");
      let rs = [row];
      for (let i = 0n; i < n; i++)
        rs = rs.flatMap((r) => {
          if (--budget.left < 0n) throw Error("repetition limit exceeded");
          const local = i === 0n ? new Map(bindings) : shifted(bindings, r);
          local.set(body.params[0].id, integer(i));
          const result = expand(
            body.expr,
            local,
            i === 0n ? r : { path: r.path, to: new Map() },
            budget,
          );
          if (!result.length) throw Error("disabled action in reps");
          return result;
        });
      return rs;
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
          return expand(e.expr, bindings, row, budget);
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
      const raw = new Map(fixed);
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
    rows("q::init", fixed).map((r) => r.to),
    (s) => rows("q::step", states.get(s)),
    (s) => JSON.stringify(s),
  );
  const test = (e) => (s) => bool(evaluate(table, e, states.get(s)));
  // Protocol step atoms are false on synthetic stutters. Evaluate the
  // identity transition separately so next(x) == x also holds on stutters.
  const real = step("real transition", () => true);
  function edge(label, fn) {
    return step(label, (s, _, t) => fn(s, t)).or(
      real.not().and(atom("stutter " + label, (s) => fn(s, s))),
    );
  }
  function alternatives(action, s) {
    return expand(
      action,
      states.get(s),
      { path: [], to: new Map() },
      { left: BigInt(choices) },
    ).map((r) => shifted(states.get(s), r));
  }
  function matches(candidate, t) {
    return [...vars.values()].every((id) =>
      equal(candidate.get(id), states.get(t).get(id)),
    );
  }
  function transition(e) {
    const refs = [];
    const lookup = Object.create(null);
    const rewrite = (x) => {
      if (x.opcode === "next") {
        const id = -1 - refs.length;
        refs.push(x.args[0]);
        lookup[id] = { id, kind: "var", name: "next" + id };
        return { id, kind: "name", name: "next" + id };
      }
      if (x.args) return { ...x, args: x.args.map(rewrite) };
      return x;
    };
    const expr = rewrite(e);
    if (!refs.length) return atom("expr " + e.id, test(e));
    const extended = { ...table, ...lookup };
    return edge("next " + e.id, (s, t) => {
      const env = new Map(states.get(s));
      refs.forEach((arg, i) =>
        env.set(-1 - i, evaluate(table, arg, states.get(t))),
      );
      return bool(evaluate(extended, expr, env));
    });
  }
  function formula(e) {
    const d = table[e.id];
    if (e.kind === "name" && d?.qualifier === "temporal")
      return formula(d.expr);
    const { opcode: op, args } = e;
    if (op === "enabled")
      return atom(
        "enabled " + e.id,
        (s) => alternatives(args[0], s).length > 0,
      );
    if (["orKeep", "mustChange", "weakFair", "strongFair"].includes(op)) {
      const [action, projection] = args;
      const terms =
        projection.opcode === "Set" ? projection.args : [projection];
      const changed = (a, b) =>
        terms.some((x) => !equal(evaluate(table, x, a), evaluate(table, x, b)));
      const taken = edge(op + " " + e.id, (s, t) => {
        if (!changed(states.get(s), states.get(t))) return op === "orKeep";
        return alternatives(action, s).some((r) => matches(r, t));
      });
      if (op === "orKeep" || op === "mustChange") return taken;
      const enabled = atom("enabled change " + e.id, (s) =>
        alternatives(action, s).some((r) => changed(states.get(s), r)),
      );
      const premise =
        op === "weakFair"
          ? enabled.always().eventually()
          : enabled.eventually().always();
      return premise.implies(taken.eventually().always());
    }
    if (d?.qualifier === "action")
      return edge("action " + e.id, (s, t) =>
        alternatives(e, s).some((r) => matches(r, t)),
      );
    if (["always", "eventually", "not", "next"].includes(op))
      return formula(args[0])[op]();
    if (
      ["and", "or", "implies", "until", "leadsTo"].includes(op) &&
      args.length
    )
      return args.map(formula).reduce((a, b) => a[op](b));
    if (op === "iff") {
      const [a, b] = args.map(formula);
      return a.implies(b).and(b.implies(a));
    }
    if (op === "ite") {
      const [a, b, c] = args.map(formula);
      return a.and(b).or(a.not().and(c));
    }
    return transition(e);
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
