"""Verify an exported prepare/vote graph and replay every returned trace."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
import stateright as sr


def load(binary, options):
    data = subprocess.check_output([binary, *options], text=True)
    labels, edges = [], []
    for line in data.splitlines():
        kind, key, value = line.split("\t")
        if kind == "S" and int(key) == len(labels):
            labels.append(value.split(",") if value else [])
            edges.append([])
        elif kind == "A" and edges and key:
            edges[-1].append((key, int(value)))
        else:
            raise ValueError(f"malformed graph row {line!r}")
    if not edges or any(not 0 <= t < len(edges) for row in edges for _, t in row):
        raise ValueError("incomplete graph")
    return labels, edges


def export(path, labels, edges):
    atoms = sorted({f for row in labels for f in row} | {"hazard"})
    events = {a.split()[0] for row in edges for a, _ in row}
    graph = {
        "format": "scout/1",
        "mode": "Terminal",
        "initial": [0],
        "atoms": dict.fromkeys(atoms, "state") | dict.fromkeys(sorted(events), "step"),
        "rows": [
            {
                "truth": facts,
                "actions": [dict(name=a, to=t, truth=[a.split()[0]]) for a, t in steps],
            }
            for facts, steps in zip(labels, edges)
        ],
    }
    path.write_text(json.dumps(graph) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("driver", type=Path)
    parser.add_argument("--engine", default=os.getenv("SR_ENGINE"))
    parser.add_argument("--save", type=Path, help="write a scout/1 graph")
    parser.add_argument("--clean", action="store_true")
    parser.add_argument("--flip-report", action="store_true")
    parser.add_argument("--no-retry", action="store_true")
    args = parser.parse_args()
    options = [f"--{k.replace('_', '-')}" for k, v in vars(args).items() if v is True]
    labels, edges = load(args.driver.resolve(), options)
    if args.save:
        export(args.save, labels, edges)
    model = sr.Model([0], edges.__getitem__)
    hazard = sr.atom("hazard", lambda s: "hazard" in labels[s])
    bad = {"unanimityViolation", "prematureDecision", "conflictingReports"}

    def done(s):
        return "allReported" in labels[s] and "hazard" not in labels[s]

    report = model.check(
        sr.ltl("report consistency", (~hazard).always()),
        sr.invariant("agreement and unanimity", lambda s: bad.isdisjoint(labels[s])),
        sr.always_reachable("recovery", done),
        sr.ltl("completion", sr.atom("done", done).eventually()),
        sr.reachable("positive commit", lambda s: "commit" in labels[s]),
        sr.reachable("positive abort", lambda s: "abort" in labels[s]),
        engine=args.engine,
    )
    if not report.complete or report.complete.states != len(labels):
        raise RuntimeError("graph was incomplete or contained unreachable states")
    print(report.complete)
    for result in report.results:
        print(result.name, result.verdict, result.reason)
        if result.trace:
            model.replay(result.trace)
            if result.verdict == "Violated":
                print("  ", [h.action for h in result.trace.prefix])
    # Treat the two negative controls as regression tests.
    broken = args.flip_report or (args.no_retry and not args.clean)
    progress = "Violated" if broken else "Verified"
    expected = [
        "Violated" if args.flip_report else "Verified",
        "Verified",
        progress,
        progress,
        "Witness",
        "Witness",
    ]
    if [r.verdict for r in report.results] != expected:
        raise SystemExit(f"expected {expected}")


if __name__ == "__main__":
    main()
