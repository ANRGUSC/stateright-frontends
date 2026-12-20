"""Check nested path quantifiers independently using finite graph reachability."""

import argparse
import subprocess
import json
from oracle import build, case, check, closure, require, run


def verify(seed, model=None):
    c = case(seed) if model is None else model
    req, rows, _ = build(c)
    g = c["graph"]
    all_states = set(range(len(g)))
    p, q = ({i for i in all_states if c[key] >> i & 1} for key in ("p", "q"))
    # Add exactly the stutters admitted by the completion mode.
    g = [row + ([(i, 0)] if c["mode"] == "Tlc" or not row else [])
         for i, row in enumerate(g)]
    reach = [closure(g, [i], all_states) for i in all_states]
    can_p = {i for i in all_states if reach[i] & p}

    def recurring(s, allowed, left, right):
        # A path staying in allowed can visit both sets infinitely often
        # iff it can enter a nonempty closed walk through both sets.
        for a in closure(g, [s], allowed) & left:
            after = closure(g, [t for t, _ in g[a]], allowed)
            if a in after and any(a in closure(g, [b], allowed) for b in after & right):
                return True
        return False

    nodes = req["nodes"]
    def node(op, left, right=0):
        nodes.append(dict(op=op, name="", left=left, right=right))
        return len(nodes) - 1

    def gf(index):
        return node("always", node("eventually", index))

    efp = node("exists", node("eventually", 0))
    gfq = gf(1)
    checks = [
        # A G (E F p)
        (node("forall", node("always", efp)), lambda s: reach[s] <= can_p),
        # E (GF p & GF q), requiring the same path.
        (node("exists", node("and", gf(0), gfq)),
         lambda s: recurring(s, all_states, p, q)),
        # E (G (E F p) & GF q)
        (node("exists", node("and", node("always", efp), gfq)),
         lambda s: recurring(s, can_p, q, q)),
        # A (GF q -> GF p), dual to a reachable q-cycle avoiding p.
        (node("forall", node("implies", gfq, gf(0))),
         lambda s: not any(recurring(i, all_states - p, q, q) for i in reach[s])),
    ]
    req["queries"] = [dict(kind="ctlstar", root=i, fair=[]) for i, _ in checks]
    want = ["Verified" if all(test(s) for s in c["initial"]) else "Violated"
            for _, test in checks]
    got = check("stateright-engine", req, rows)
    require(got == want, (seed, got, want))


def malformed():
    req, _, _ = build(case(7))
    nodes = req["nodes"]
    nodes.append(dict(op="exists", name="", left=2, right=0))  # step atom
    nodes.append(dict(op="forall", name="", left=1, right=0))
    for kind, root, fair in [
        ("ctlstar", len(nodes) - 2, []),
        ("ctlstar", req["queries"][2]["root"], []),  # unbound eventually
        ("ctlstar", len(nodes) - 1, [dict(id=2, strong=True)]),
        ("ltl", len(nodes) - 1, []),
    ]:
        req["queries"] = [dict(kind=kind, root=root, fair=fair)]
        for exe in ("stateright-engine", "stateright-upstream"):
            p = subprocess.run([exe], input=json.dumps(req) + "\n", text=True,
                               capture_output=True, timeout=5)
            require(p.returncode and not p.stdout, (kind, root, exe, p))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    malformed()
    if args.smoke:
        # From 0, stay at 0 or move irreversibly to 1. Both have self-loops.
        # AG EF p holds; E(GF p & GF q) fails because p/q never recur together.
        model = dict(seed=0, graph=[[(0, 0), (1, 1)], [(1, 0)]],
                     mode="Terminal", initial=[0], p=2, q=1, fair=[], neg=0)
        verify(0, model)
        run(model)  # independent invariant/LTL controls on both backends
        print("Packaged engines passed nested CTL*, invariant and LTL controls.")
        raise SystemExit(0)
    for i in range(1000):
        verify(i)
    print("4,000 CTL* verdicts matched the graph oracle. 8 malformed requests rejected.")
