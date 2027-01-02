"""Fail closed on incomplete graphs, disagreement, inappropriate goals and missing solvers."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

import stateright as sr


def main():
    with tempfile.TemporaryDirectory() as td:
        path = Path(td, "events")
        os.environ.update(SR_SYMBOLIC="manyan", SR_SYMBOLIC_REPORT=str(path))
        def events():
            result = [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []
            path.unlink(missing_ok=True)
            return result

        m = sr.Model([0], lambda i: [("step", i + 1)] if i < 3 else [])
        safe = sr.invariant("bound", lambda i: i <= 3)
        fault = sr.invariant("late failure", lambda i: i != 3)
        assert m.check(safe, limits={"states": 2}).results[0].verdict == "Inconclusive"
        assert not events()
        end = sr.atom("end", lambda i: i == 3)
        q = m.check(sr.ltl("finish", end.eventually()), sr.always_reachable("can", lambda i: i == 3))
        assert [r.verdict for r in q.results] == ["Verified", "Verified"]
        assert not events()
        multi = sr.Model([0, 1], lambda i: [])
        assert multi.check(safe).results[0].verdict == "Verified"
        assert events()[0]["policy"] == "multiple initial states"
        os.environ["MANYAN"] = str(Path(td, "absent"))
        r = m.check(fault).results[0]
        assert r.verdict == "Violated" and events()[0]["status"] == "fallback"
        m.replay(r.trace)
        # A false safe verdict must lose to the independently evaluated predicate.
        fake = Path(td, "wrong")
        fake.write_text("#!/bin/sh\necho 'Model checking completed. No error has been found in behaviors of up to 3 steps.'\n")
        fake.chmod(0o755)
        os.environ["MANYAN"] = str(fake)
        assert m.check(fault).results[0].verdict == "Violated"
        assert events()[0]["policy"] == "verdict mismatch"
        os.environ["SR_SYMBOLIC"] = "off"
        req = dict(version="stateright/arithmetic-1", choices=2, depth=3,
                   initial=[0], next=[["add", ["state", 0], 1]], bad=["eq", ["state", 0], 4])
        def direct(d):
            p = subprocess.run(["stateright-engine"], input=json.dumps(d)+"\n",
                               text=True, capture_output=True, timeout=5)
            return json.loads(p.stdout) if p.returncode == 0 else None
        assert direct(req)["verdict"] == "safe_through"
        assert direct(dict(req, depth=4))["inputs"] == [0]*4
        assert direct(dict(req, fair=[])) is None
        assert direct(dict(req, bad=["div", 2, 0])) is None
        assert direct(dict(req, bad="input")) is None
        assert direct(dict(req, next=[["sub", 0, 1]])) is None
        print("cutoff, temporal, multiple roots, missing solver, replay and arithmetic boundaries passed")


if __name__ == "__main__":
    main()
