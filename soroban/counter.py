from pathlib import Path

import stateright as sr
from frontend import model

WORKER = Path(__file__).resolve().parent / "target/debug/soroban-counter"


WASM = WORKER.parents[1] / "wasm32v1-none/release/soroban_counter.wasm"


def counter(depth=3, *, wasm=None):
    return model(WORKER, ("inc", "reset"), depth, wasm=wasm)


def check(backend="stateright-tl", *, wasm=None):
    m = counter(wasm=wasm)
    return m.check(
        sr.invariant("bounded", lambda s: 0 <= s.value <= len(s.calls)),
        sr.reachable("reset clears", lambda s: s.calls == ("inc", "reset") and s.value == 0),
        sr.invariant("at most one", lambda s: s.value <= 1),
        backend=backend,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("backend", nargs="?", default="stateright-tl")
    parser.add_argument("--wasm", action="store_true", help="execute the compiled counter")
    args = parser.parse_args()
    wasm = WASM if args.wasm else None
    for result in check(args.backend, wasm=wasm).results:
        print(result.name, result.verdict)
        if result.trace:
            counter(wasm=wasm).replay(result.trace)
            for hop in result.trace.prefix:
                print(" ", hop.action, "->", hop.to.value)
