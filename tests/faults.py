"""Deterministic negative tests of protocol decoding, evidence and re-expansion."""

import json
import os
import random
import subprocess
import tempfile
from copy import deepcopy
from pathlib import Path

from oracle import case, build, require
from inspect_trace import html, validate


def malformed():
    req, rows, _ = build(case(1))
    req["queries"] = req["queries"][:1]
    data = json.dumps(req).encode()
    for i in range(100):
        j = random.Random(i).randrange(1, len(data) - 2)
        yield data[:j] + (b"\xff" if i % 2 else b"")
    for key, value in (
        ("mode", "bad"),
        ("version", "v3"),
        ("initial", [2]),
        ("queries", []),
        ("nodes", []),
        ("limits", {"ignored": 0}),
        ("limits", {"depth": -1}),
    ):
        yield json.dumps({**req, key: value}).encode()
    for i in range(25):
        bad = deepcopy(req)
        bad["queries"][0]["root"] = i + len(req["nodes"])
        yield json.dumps(bad).encode()
        bad = deepcopy(req)
        bad["queries"][0].update(
            kind="ltl", fair=[dict(id=i + len(req["nodes"]), strong=False)]
        )
        yield json.dumps(bad).encode()
        bad = deepcopy(req)
        bad["nodes"][0]["op"] = "op" + str(i)
        yield json.dumps(bad).encode()
        yield data + b"\n" + json.dumps(
            dict(actions=[], truth=[i + len(req["nodes"])])
        ).encode()


def reject(fn, fragment):
    try:
        fn()
    except ValueError as e:
        require(fragment in str(e), str(e))
        return
    raise RuntimeError("accepted " + fragment)


def mutations(folder):
    path = folder / "loss.json"
    cmd = ["python3", "python/lab.py", "delivery", "both", "0"]

    def run(args=cmd, **options):
        return subprocess.run(
            args, env=dict(os.environ, **options), capture_output=True, timeout=10
        )

    run(SR_RECORD=str(path)).check_returncode()
    require(run(SR_RECORD=str(path)).returncode > 0, "clobbered evidence")
    run(SR_REPLAY=str(path)).check_returncode()
    require(run(cmd[:-1] + ["1"], SR_REPLAY=str(path)).returncode > 0, "stale model")
    d = json.loads(path.read_text())
    validate(d)
    for key in ("upstream", "tl"):
        for field, value, failure in [
            ("slot", 20, "slot"),
            ("to", 1, "hop mismatch"),
            ("action", "other", "hop mismatch"),
        ]:
            broken = deepcopy(d)
            broken[key]["results"][2]["trace"]["cycle"][0][field] = value
            reject(lambda: validate(broken), failure)
        for flag in [True, False]:
            broken = deepcopy(d)
            q = broken["request"]["queries"]
            q[2]["fair"] = q[3 + int(flag)]["fair"]
            reject(lambda: validate(broken), "unfair cycle")
        broken = deepcopy(d)
        broken[key]["complete"]["depth"] = 0
        reject(lambda: validate(broken), "graph mismatch")
        broken = deepcopy(d)
        broken[key]["results"][2]["trace"]["cycle"] = []
        reject(lambda: validate(broken), "missing loop")
    d["rows"][0]["actions"][0]["name"] = "</script><em>label</em>"
    require("</script><em>" not in html(d), "embedded markup")
    # A transition function changing on the second visit must be detected.
    req = dict(
        version="stateright/1",
        mode="Terminal",
        initial=[0],
        limits={},
        nodes=[dict(name="ok", op="state", left=0, right=0)],
        queries=[dict(kind="invariant", root=0, fair=[])],
    )
    lines = [req, dict(truth=[0], actions=[]), dict(truth=[], actions=[])]
    p = subprocess.run(
        ["stateright-both"],
        input="".join(json.dumps(x) + "\n" for x in lines),
        capture_output=True,
        text=True,
        timeout=5,
    )
    require(p.returncode > 0 and "changed on re-expansion" in p.stderr, p)


if __name__ == "__main__":
    n = 0
    for exe in ("stateright-engine", "stateright-upstream"):
        for packet in malformed():
            p = subprocess.run(
                [exe], input=packet + b"\n", capture_output=True, timeout=5
            )
            require(
                p.returncode == 1
                and p.stderr
                and b"panicked" not in p.stderr
                and b'"results"' not in p.stdout,
                (exe, packet, p),
            )
            n += 1
    with tempfile.TemporaryDirectory() as d:
        mutations(Path(d))
    print(
        n,
        "malformed requests rejected. Trace, fairness, stale replay and nondeterminism checks passed.",
    )
