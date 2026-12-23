"""Check a two-step counter, including a deliberately false invariant."""
from pathlib import Path
import sys

import stateright as sr
from move_model import machine


def run(backend="stateright-tl"):
    model = machine(Path(__file__).with_suffix(".move"), 3, ["increment", "reset"])
    report = model.check(
        sr.invariant("bounded", lambda count: count <= 2),
        sr.reachable("full", lambda count: count == 2),
        sr.invariant("below capacity", lambda count: count < 2),
        backend=backend, timeout=30,
    )
    for result in report.results:
        print(result.name, result.verdict)
        if result.trace is not None:
            model.replay(result.trace, report.mode)
            print(result.trace)
    if [r.verdict for r in report.results] != ["Verified", "Witness", "Violated"]:
        raise RuntimeError("unexpected counter results")


if __name__ == "__main__":
    run(*sys.argv[1:])
