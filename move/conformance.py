"""Generate, execute and replay bounded public API tests for Aptos and Sui."""
import argparse
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

import stateright as sr
from profiles import APTOS

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sui"))
from profiles_sui import SUI

RECIPES = APTOS | SUI
DEPTH = 3


def discover(path):
    data = path.read_bytes()
    code = re.sub(r"//[^\n]*|/\*.*?\*/", "", data.decode(), flags=re.S)
    modules = set(re.findall(r"\bmodule\s+(\w+::\w+)", code)) & RECIPES.keys()
    if len(modules) != 1:
        raise ValueError(f"{path}: expected one supported Move module")
    name = modules.pop()
    chain = "aptos" if name in APTOS else "sui"
    framework = "aptos-move/framework/aptos-stdlib" if chain == "aptos" else "crates/sui-framework/packages/sui-framework"
    dep = next((p / framework for p in path.parents if (p / framework / "Move.toml").exists()), None)
    if not dep:
        raise ValueError(f"place source under a tree containing {framework}")
    api = sorted(set(re.findall(r"\bpublic\s+(?:entry\s+)?fun\s+(\w+)", code)))
    return dict(module=name, chain=chain, path=str(path), framework=str(dep), api=api,
                sha256=sha256(data).hexdigest(), actions=list(RECIPES[name][:2]), depth=DEPTH)


def generate(plan):
    name = plan["module"]
    aptos = name in APTOS
    address = name.split("::")[0]
    lines = ["#[test_only]", f"module {address}::probe {{", f"use {name} as c;"]
    if not aptos:
        lines.append("use sui::test_scenario as ts;")
    observations = {}
    for n in range(DEPTH + 1):
        for h in product((1, 2), repeat=n):
            body, value = RECIPES[name][2](h)
            case = f"sample_{len(observations)}"
            if name == "named_addr::basic_coin":
                lines.append(f"#[test(alice = @0x42, bob = @0xb)] fun {case}(alice: signer, bob: signer) {{ {body} }}")
            elif aptos:
                lines.append(f"#[test] fun {case}() {{ {body} }}")
            else:
                lines.append(f"#[test] fun {case}() {{ let mut s = ts::begin(@0xa); {body} s.end(); }}")
            observations[h] = value
    source = "\n".join(lines + ["}"])
    missing = set(re.findall(r"\bc::(\w+)\s*(?:<|\()", source)) - set(plan["api"])
    if missing:
        raise ValueError(f"missing public functions: {sorted(missing)}")
    return source, observations


def confirm(output, status, count):
    output = re.sub(r"\x1b\[[0-9;]*m", "", output)
    rows = re.findall(r"(?m)^\s*\[\s*PASS\s*\]\s+(?:\w+::)?probe::sample_(\d+)\s*$", output)
    if status or sorted(map(int, rows)) != list(range(count)):
        raise RuntimeError(f"Move tests incomplete (status={status}, {len(rows)}/{count})\n{output[-3000:]}")


def execute(plan, root):
    source = Path(plan["path"])
    data = source.read_bytes()
    if sha256(data).hexdigest() != plan["sha256"]:
        raise ValueError("Move source changed")
    tests, obs = generate(plan)
    aptos = plan["chain"] == "aptos"
    address = plan["module"].split("::")[0]
    dependency = "AptosStdlib" if aptos else "Sui"
    edition = 'version = "0.0.1"' if aptos else 'edition = "2024"'
    location = "0x42" if aptos else "0x0"
    manifest = f'[package]\nname = "Conformance"\n{edition}\n[addresses]\n{address} = "{location}"\n'
    manifest += f'[dependencies]\n{dependency} = {{ local = {json.dumps(plan["framework"])} }}\n'
    (root / "Move.toml").write_text(manifest)
    (root / "sources").mkdir()
    (root / "sources/subject.move").write_bytes(data)
    (root / "sources/probe.move").write_text(tests)
    command = [plan["chain"], "move", "test"]
    if not aptos:
        command.extend(["--build-env", "testnet"])
    run = subprocess.run(command, cwd=root, timeout=420, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         env=dict(os.environ, RAYON_NUM_THREADS="2", SUI_CONFIG_DIR=str(root / "config")))
    confirm(run.stdout, run.returncode, len(obs))
    return obs


def check(plan):
    with TemporaryDirectory() as tmp:
        obs = execute(plan, Path(tmp))

    def successors(state):
        h, _ = state
        if len(h) < DEPTH:
            for a, label in enumerate(plan["actions"], 1):
                child = h + (a,)
                yield label, (child, obs[child])

    model = sr.Model([((), obs[()])], successors)
    report = model.check(
        sr.invariant("bounded observation", lambda s: 0 <= s[1] <= 2 * len(s[0])),
        sr.reachable("mixed schedule", lambda s: s[0] == (1, 2, 1) and s[1] > 0),
        sr.invariant("control: initial value persists", lambda s: s[1] == 0),
        backend="both",
    )
    if (not report.complete or report.complete.states != len(obs) or
            [r.verdict for r in report.results] != ["Verified", "Witness", "Violated"]):
        raise RuntimeError(str(report))
    traces = {}
    for result in report.results[1:]:
        model.replay(result.trace, report.mode)
        traces[result.verdict] = [hop.action for hop in result.trace.prefix]
    return dict(id=plan["chain"] + "/" + plan["module"], generated=True, executed=True,
                replayed=True, histories=len(obs), traces=traces, sha256=plan["sha256"])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("input", type=Path)
    init.add_argument("plan", type=Path)
    for cmd in (init, commands.add_parser("check"), commands.add_parser("replay")):
        if cmd is not init:
            cmd.add_argument("plan", type=Path)
        cmd.add_argument("--chain", choices=("aptos", "sui"))
    commands.add_parser("benchmark").add_argument("root", type=Path)
    args = cli.parse_args()
    if args.command == "benchmark":
        for line in (HERE / "upstream.sha256").read_text().splitlines():
            digest, relative = line.split()
            plan = discover((args.root / relative).resolve())
            if plan["sha256"] != digest:
                raise ValueError(f"unexpected upstream source: {relative}")
            print(json.dumps(dict(check(plan), source=relative)), flush=True)
        return
    plan = discover(args.input.resolve()) if args.command == "init" else json.loads(args.plan.read_text())
    if args.chain and args.chain != plan["chain"]:
        cli.error("selected chain does not match source")
    if args.command == "init":
        generate(plan)
        args.plan.write_text(json.dumps(plan, indent=2))
    else:
        if plan != discover(Path(plan["path"])):
            raise ValueError("source or plan changed")
        result = dict(check(plan), source=plan["path"])
        evidence = args.plan.with_name(args.plan.name + ".result.json")
        if args.command == "check":
            evidence.write_text(json.dumps(result, indent=2))
        elif json.loads(evidence.read_text()) != result:
            raise ValueError("replay did not reproduce recorded traces")
        print(json.dumps(result))


if __name__ == "__main__":
    main()
