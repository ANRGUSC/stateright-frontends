from pathlib import Path
import sys

import stateright as sr
from frontend import model

WORKER = Path(__file__).resolve().parent / "target/debug/soroban-counter"


def counter(depth=3):
    return model(WORKER, ("inc", "reset"), depth)


def check(backend="stateright-tl"):
    m = counter()
    return m.check(
        sr.invariant("bounded", lambda s: 0 <= s.value <= len(s.calls)),
        sr.reachable("reset clears", lambda s: s.calls == ("inc", "reset") and s.value == 0),
        sr.invariant("at most one", lambda s: s.value <= 1),
        backend=backend,
    )


if __name__ == "__main__":
    for result in check(*sys.argv[1:]).results:
        print(result.name, result.verdict)
        if result.trace:
            counter().replay(result.trace)
            for hop in result.trace.prefix:
                print(" ", hop.action, "->", hop.to.value)
