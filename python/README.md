# Python 3.10+

Install one [checker](../README.md#start-with-one-library). From the repository root, use a virtual environment.

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install ./python
python3 python/channel.py stateright-tl Terminal 4
python3 python/channel.py stateright Tlc 4
```

The package has no runtime dependencies. Import it as `stateright`. The [channel harness](channel.py) demonstrates all operators and the two fairness strengths. The [short example](../README.md#start-with-one-library) prints a loss cycle.

```python
from dataclasses import dataclass
import stateright as sr

@dataclass(frozen=True)
class Replica:
    up: bool
    committed: bool

def successors(s):
    if not s.up:
        yield "restart", Replica(True, s.committed)
    else:
        yield "crash", Replica(False, s.committed)
        if not s.committed:
            yield "commit", Replica(True, True)

m = sr.Model([Replica(True, False)], successors)
committed = sr.atom("committed", lambda s: s.committed)
commit = sr.step("write", lambda s, a, t: a == "commit")
restart = sr.step("boot", lambda s, a, t: a == "restart")
report = m.check(
    sr.reachable("write can persist", lambda s: s.committed and not s.up),
    sr.ltl("durability", committed.implies(committed.next()).always()),
    sr.ltl("progress", committed.eventually(), sr.strong(commit), sr.weak(restart)),
    backend="stateright-tl", limits={"states": 4}, timeout=10,
)
for r in report.results:
    print(r.name, r.verdict, r.reason)
    if r.trace is not None:
        m.replay(r.trace, report.mode)
```

The expected results are Witness, Verified and Verified. Changing restart to discard the commit makes durability fail.

- `Model(initial, next, key=...)` accepts an iterable of initial states and a callback yielding ordered `(action, target)` pairs. Use exact hashable keys. Dictionaries and lists need a canonical key. A frozen dataclass with immutable fields is a good default.
- Direct queries are `invariant`, `reachable` and `always_reachable`. Supply predicates returning a Python bool. Formulas use `atom`, `step`, `~`, `&`, `|`, `implies`, `next`, `always`, `eventually`, `until`, `weak_until`, `release` and `leads_to`. Parenthesize Boolean operations. Python's short-circuit operators cannot construct formulas.
- `check(*properties, backend=..., mode=..., limits=..., engine=..., timeout=...)` uses seconds for the optional process timeout. A custom executable must match the selected backend. The [common limits](../PROTOCOL.md#wire-contract) are dictionary keys. A missing `complete` value means the graph could not be closed.
- `Trace` and `Hop` are frozen dataclasses. Replay raises on an invalid path. A failing callback aborts the check. Protocol and process failures raise exceptions. Run `python3 -m unittest discover -s python` with both executables on PATH.

## Compare the engines

The library defaults to Stateright-TL. Set `backend="both"` to compare TL and original Stateright. Install all three executables for this mode. See the [capability table](../README.md#select-a-backend), the [eight example protocols](../docs/) and [recording and replay](../docs/replay.md).
