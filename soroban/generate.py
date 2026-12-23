"""Generate a local Soroban SDK call model from contractspecv0."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

import stateright as sr
from counter import WASM, WORKER

DOMAINS = {
    "u32": [{"u32": 1}, {"u32": 3}],
    "bool": [{"bool": False}, {"bool": True}],
    "string": [{"string": "Ada"}, {"string": "Ben"}],
    "symbol": [{"symbol": "A"}, {"symbol": "B"}],
    "address": [{"actor": 0}, {"actor": 1}],
}


def worker(*args):
    p = subprocess.run([WORKER, *args], capture_output=True, text=True, timeout=30)
    if p.returncode:
        raise RuntimeError(f"SDK worker failed on {args}: {p.stderr[:1000]}")
    return json.loads(p.stdout)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def supported(t):
    if isinstance(t, str):
        return t in DOMAINS or t == "void"
    if "result" in t:
        return supported(t["result"]["ok_type"])
    return "vec" in t and supported(t["vec"]["element_type"])


def matches(t, value):
    if isinstance(t, str):
        return value == "void" if t == "void" else isinstance(value, dict) and t in value
    if "result" in t:
        return matches(t["result"]["ok_type"], value)
    return (isinstance(value, dict) and isinstance(value.get("vec"), list)
            and all(matches(t["vec"]["element_type"], v) for v in value["vec"]))


def generate(module):
    spec = worker("--spec", module)
    actions, outputs, skipped = [], {}, {}
    for entry in spec:
        if "function_v0" not in entry:
            continue
        f = entry["function_v0"]
        name = f["name"]
        types = [arg["type_"] for arg in f["inputs"]]
        out = (f["outputs"] or ["void"])[0]
        if name == "__constructor" and types:
            raise ValueError("constructor arguments require a custom fixture")
        if name.startswith("__") or not supported(out) or any(
                not isinstance(t, str) or t not in DOMAINS for t in types):
            skipped[name] = {"inputs": types, "result": out}
            continue
        outputs[name] = out
        for i in range(2 if types else 1):
            actions.append([name, [DOMAINS[t][i] for t in types]])
    if not actions:
        raise ValueError(f"no supported contract functions: {skipped}")
    return dict(module=str(module.resolve()), sha256=digest(module), actions=actions,
                outputs=outputs, skipped=skipped, depth=2)


def model(plan):
    module = Path(plan["module"])
    depth, actions = plan["depth"], plan["actions"]
    if type(depth) is not int or depth < 1 or not actions:
        raise ValueError("expected positive depth and at least one action")
    if digest(module) != plan["sha256"]:
        raise ValueError("Wasm changed since generation")
    labels = tuple(json.dumps(a, sort_keys=True) for a in actions)
    if len(set(labels)) != len(labels):
        raise ValueError("duplicate calls")

    def successors(state):
        calls, _ = state
        if len(calls) < depth:
            for a in labels:
                next_calls = calls + (a,)
                values = worker("--history", module, *next_calls)
                yield a, (next_calls, json.dumps(values, sort_keys=True))

    return sr.Model([((), "[]")], successors)


def check(path, oracle=None):
    plan = json.loads(path.read_text())
    m = model(plan)
    depth = plan["depth"]

    def compatible(state):
        calls, results = state
        values = json.loads(results)
        actions = [json.loads(c) for c in calls]
        return (len(actions) == len(values)
                and all(matches(plan["outputs"][a[0]], v) for a, v in zip(actions, values))
                and (oracle is None or oracle(actions) == values))

    report = m.check(
        sr.invariant("ABI and expected results", compatible),
        sr.reachable("complete history", lambda s: len(s[0]) == depth),
        backend="both", timeout=300,
    )
    n = sum(len(plan["actions"]) ** i for i in range(depth + 1))
    if (not report.complete or report.complete.states != n or
            [r.verdict for r in report.results] != ["Verified", "Witness"]):
        raise RuntimeError(f"incomplete or unexpected results: {report}")
    trace = report.results[1].trace
    m.replay(trace, report.mode)
    evidence = {"plan": digest(path), "steps": [
        [h.slot, h.action, json.loads(h.to[1])] for h in trace.prefix
    ]}
    path.with_suffix(".trace.json").write_text(json.dumps(evidence, indent=2))
    return n


def replay(path):
    evidence = json.loads(path.with_suffix(".trace.json").read_text())
    plan = json.loads(path.read_text())
    if evidence["plan"] != digest(path) or len(evidence["steps"]) != plan["depth"]:
        raise ValueError("stale or incomplete witness")
    calls, hops = (), []
    for slot, label, values in evidence["steps"]:
        calls += (label,)
        hops.append(sr.Hop(slot, label, (calls, json.dumps(values, sort_keys=True))))
    model(plan).replay(sr.Trace(((), "[]"), tuple(hops), ()))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="cmd", required=True)
    init = commands.add_parser("init")
    init.add_argument("module", type=Path)
    init.add_argument("plan", type=Path)
    for cmd in ("check", "replay"):
        commands.add_parser(cmd).add_argument("plan", type=Path)
    commands.add_parser("benchmark")
    args = cli.parse_args()
    if args.cmd == "init":
        args.plan.write_text(json.dumps(generate(args.module), indent=2))
    elif args.cmd == "check":
        print(json.dumps({"histories": check(args.plan), "backend": "both"}))
    elif args.cmd == "replay":
        replay(args.plan)
        print(json.dumps({"replayed": True}))
    else:
        benchmark()


def reference(contract, actions):
    """Independent expectations for the selected upstream methods."""
    count, paused, actors = 0, False, [0, 0]
    for name, args in actions:
        if contract == "alloc":
            n = args[0]["u32"]
            yield {"u32": n * (n - 1) // 2}
        elif contract == "auth":
            actor = args[0]["actor"]
            actors[actor] += args[1]["u32"]
            yield {"u32": actors[actor]}
        elif contract == "hello_world":
            yield {"vec": [{"string": "Hello"}, args[0]]}
        elif contract == "logging":
            yield "void"
        elif contract == "pause":
            if name == "set":
                paused = args[0]["bool"]
                yield "void"
            else:
                yield {"bool": paused}
        else:
            if name in ("increment", "inc"):
                count += args[0]["u32"] if args else 1
            yield {"u32": count}


def benchmark():
    revision = "b46f4e0c9dccc9e51980b559915f52d8b94e9236"
    source = f"https://github.com/stellar/soroban-examples/tree/{revision}/"
    for name in ("alloc", "auth", "custom_types", "errors", "events", "hello_world",
                 "increment", "logging", "other_custom_types", "pause"):
        module = WASM.parent / "examples" / (name + ".wasm")
        plan = generate(module)
        if name == "other_custom_types":
            plan["actions"] = [a for a in plan["actions"] if a[0] in ("inc", "get_count")]
        if name == "errors":
            plan["depth"] = 5
        path = module.with_suffix(".json")
        path.write_text(json.dumps(plan, indent=2))
        n = check(path, lambda actions: list(reference(name, actions)))
        replay(path)
        print(json.dumps(dict(id=name, source=source + name, generated=True, executed=True,
                              replayed=True, histories=n, depth=plan["depth"],
                              actions=len(plan["actions"]), backend="both",
                              sha256=plan["sha256"])), flush=True)


if __name__ == "__main__":
    main()
