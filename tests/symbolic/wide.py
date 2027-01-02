"""Wide alphabet with two nontrivial steps and a late fault outside the probe."""
import stateright as sr


def steps(s):
    if s == 0:
        return [(str(i), 1 if i < 511 else 2) for i in range(512)]
    return [("finish", 3)] if s == 2 else [("idle", s)]


m = sr.Model([0], steps)
r = m.check(sr.invariant("safe", lambda s: s <= 3),
            sr.invariant("late", lambda s: s != 3),
            sr.reachable("end", lambda s: s == 3), backend="stateright-tl")
assert [x.verdict for x in r.results] == ["Verified", "Violated", "Witness"]
for x in r.results:
    if x.trace:
        m.replay(x.trace, r.mode)
        assert x.trace.prefix[0].slot == 511
    print(x.name, x.verdict)
