from pathlib import Path

import stateright as sr
from objects import checked_model


def observation(history):
    return 2 * history.count("award") + history.count("send") % 2


def check():
    model = checked_model(Path(__file__).with_suffix(".move"), ["award", "send"], 3, observation)
    report = model.check(
        sr.invariant("one point per award", lambda s: s.value // 2 == s.history.count("award")),
        sr.reachable("Bob owns a badge with two points", lambda s: s.value == 5),
        sr.invariant("Alice keeps every scored badge", lambda s: s.value < 2 or s.value % 2 == 0),
        backend="both",
    )
    if report.complete.states != 15 or [r.verdict for r in report.results] != [
        "Verified", "Witness", "Violated"
    ]:
        raise RuntimeError("unexpected badge results")
    for result in report.results:
        print(result.name, result.verdict)
        if result.trace is not None:
            model.replay(result.trace, report.mode)
            print(result.trace)


if __name__ == "__main__":
    check()
