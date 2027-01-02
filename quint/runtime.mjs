// Keep all dependencies on Quint's internal evaluator API here. Pinned in package.json.
import {
  Builder,
  buildExpr,
} from "./node_modules/@informalsystems/quint/dist/src/runtime/impl/builder.js";
import { Context } from "./node_modules/@informalsystems/quint/dist/src/runtime/impl/Context.js";
import { rv } from "./node_modules/@informalsystems/quint/dist/src/runtime/impl/runtimeValue.js";
import { noExecutionListener } from "./node_modules/@informalsystems/quint/dist/src/runtime/trace.js";
import { right } from "@sweet-monads/either";

export function unwrap(result) {
  if (result.isLeft()) throw Error(result.value.message);
  return result.value;
}

export function evaluate(table, e, bindings) {
  // A fresh context prevents cached vals leaking between states or sibling choices.
  // Resolve external lexical bindings by declaration ID, including shadowed names.
  const builder = new Builder(
    {
      has: (id) => Object.hasOwn(table, id),
      get(id) {
        const def = table[id];
        return def && bindings.has(def.id) ? { ...def, kind: "var" } : def;
      },
    },
    false,
  );
  const ctx = new Context(
    noExecutionListener,
    () => {
      throw Error("unexpected random choice");
    },
    builder.varStorage,
  );
  for (const [id, val] of bindings)
    builder.getVar({ id, name: String(id) }).value = right(val);
  const result = unwrap(buildExpr(builder, e)(ctx));
  if (builder.varStorage.nextVars.some((r) => r.value.isRight()))
    throw Error("assignment inside a value expression");
  return result;
}

export function bool(v) {
  const e = rv.toQuintEx(v);
  if (e.kind !== "bool") throw Error("expected Boolean predicate");
  return e.value;
}

// Keep distinct Quint constructors distinct and eliminate iteration-order dependence.
function render(e) {
  if (e.kind === "int")
    return Number.isSafeInteger(Number(e.value))
      ? Number(e.value)
      : { int: String(e.value) };
  if (e.kind !== "app") return e.value;
  let a = e.args.map(render);
  if (e.opcode === "Rec")
    a = a.flatMap((x, i) => (i % 2 ? [] : [[x, a[i + 1]]]));
  if (["Set", "Map", "Rec"].includes(e.opcode))
    a = a
      .map((x) => JSON.stringify(x))
      .sort()
      .map((x) => JSON.parse(x));
  return { [e.opcode]: a };
}
export const display = (v) => render(rv.toQuintEx(v));

export const integer = rv.mkInt;
export const equal = (a, b) =>
  JSON.stringify(display(a)) === JSON.stringify(display(b));

export function constant(decl, literal) {
  const kind = decl.typeAnnotation.kind;
  if (kind === "int" && /^-?[0-9]+$/.test(literal))
    return integer(BigInt(literal));
  if (kind === "bool" && ["true", "false"].includes(literal))
    return rv.mkBool(literal === "true");
  if (kind === "str" && typeof JSON.parse(literal) === "string")
    return rv.mkStr(JSON.parse(literal));
  throw Error("invalid or unsupported constant: " + decl.name);
}
