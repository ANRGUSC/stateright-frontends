"""Two accounts compete for one unit in a local Aptos simulation."""
from pathlib import Path
import sys

import stateright as sr
from ledger import Call, ledger


def allocation():
    return ledger(
        Path(__file__).with_suffix(""),
        ("publisher", "alice", "bob"),
        [Call("publisher", "allocation::start", ("u64:1",))],
        {name: Call(name, "allocation::claim", ("u64:1",), (7,))
         for name in ("alice", "bob")},
        [("publisher", "allocation::Pool"), ("alice", "allocation::Receipt"),
         ("bob", "allocation::Receipt")],
        depth=2,
    )


def conserved(state):
    pool = state.resource(0)
    paid = sum(int((state.resource(i) or {}).get("amount", 0)) for i in (1, 2))
    return int(pool["remaining"]) + paid == 1 and int(pool["awards"]) == paid


def run(backend="both"):
    with allocation() as model:
        report = model.check(
            sr.invariant("conservation and rollback", conserved),
            sr.reachable("second request rejected", lambda s: s.abort == 7),
            sr.invariant("Alice always wins", lambda s: s.resource(2) is None),
            backend=backend, timeout=180,
        )
        for result in report.results:
            print(result.name, result.verdict)
            if result.trace is not None:
                model.replay(result.trace, report.mode)
                print([hop.action for hop in result.trace.prefix])
        return report


if __name__ == "__main__":
    run(*sys.argv[1:])
