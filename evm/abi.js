import { readFileSync, realpathSync } from "node:fs";
import { basename, dirname, resolve, sep } from "node:path";
import { Interface } from "ethers";
import { compile } from "./frontend.js";

const [alice, bob] = ["1", "2"].map(d => "0x" + d.repeat(40));

// Resolve only local source units. Store the import closure so checks and
// subsequent replays do not consult the working tree or package registry.
export function bundle(file, name, root = dirname(file)) {
  const base = realpathSync(root);
  const entry = realpathSync(file).slice(base.length + 1);
  const sources = Object.create(null);
  function resolveImport(unit) {
    const path = realpathSync(resolve(base, unit));
    if (!path.startsWith(base + sep) || !path.endsWith(".sol"))
      throw new Error("expected a Solidity source inside " + base);
    const content = readFileSync(path, "utf8");
    sources[unit] = { content };
    return { contents: content };
  }
  if (!realpathSync(file).startsWith(base + sep)) throw new Error("outside import root");
  resolveImport(entry);
  const { abi } = compile({ entry, sources, resolveImport }, name);
  return { source: { entry, sources }, abi };
}

function sample(p, address) {
  if (p.isTuple()) return p.components.map(c => sample(c, address));
  if (p.isArray()) {
    if (p.arrayLength > 32) throw new Error("fixed array too large for sampling");
    return Array.from({ length: p.arrayLength < 0 ? 1 : p.arrayLength },
      () => sample(p.arrayChildren, address));
  }
  if (/^u?int\d+$/.test(p.type)) return "1";
  if (p.type === "bool") return true;
  if (p.type === "address") return address;
  if (p.type === "string") return "sample";
  if (p.type.startsWith("bytes")) return "0x" + "00".repeat(Number(p.type.slice(5)) || 1);
  throw new Error("unsupported ABI input " + p.type);
}

export function harness(abi, { methods, endowment, constructorArgs } = {}) {
  const iface = new Interface(abi);
  const payable = iface.deploy.payable || abi.some(f =>
    f.type === "constructor" && f.stateMutability === "payable");
  const actions = [], reads = [], omitted = [];
  iface.forEachFunction(f => {
    const method = f.format("sighash");
    if (f.constant) {
      if (!f.inputs.length && reads.length < 2) reads.push({ method, from: alice });
      else omitted.push(method);
      return;
    }
    if (methods ? !methods.includes(method) : actions.length >= 4) {
      omitted.push(method);
      return;
    }
    const args = f.inputs.map(p => sample(p, bob));
    iface.encodeFunctionData(f, args);
    actions.push({ label: method, method, from: alice, args, value: f.payable ? 1n : 0n });
  });
  if (!actions.length || (methods && methods.length !== actions.length))
    throw new Error("expected matching non-view ABI functions");
  // Include a second sender for a call with the fewest arguments.
  const first = actions.reduce((a, b) => a.args.length <= b.args.length ? a : b);
  const args = iface.getFunction(first.method).inputs.map(p => sample(p, alice));
  actions.push({ ...first, args, from: bob, label: first.method + " [second caller]" });
  constructorArgs ??= iface.deploy.inputs.map(p => sample(p, alice));
  iface.encodeDeploy(constructorArgs);
  return { omitted, options: {
    depth: 2, accounts: { [alice]: 1000n, [bob]: 1000n }, deployer: alice,
    constructorArgs, endowment: endowment ?? (payable ? 1n : 0n), actions, reads,
  } };
}

export function generate(file, name = basename(file, ".sol"), root, config) {
  const { source, abi } = bundle(file, name, root);
  return { name, source, ...harness(abi, config) };
}
