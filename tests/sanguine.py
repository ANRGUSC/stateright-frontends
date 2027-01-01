"""Independent wire oracle and explicit Sanguine identity/evidence checks."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from oracle import build, case, check, require
from ctlstar import verify, verify_fair

ENGINE = "sanguine-engine"
ROOT = Path(__file__).resolve().parents[1]


def main():
    # Known fairness-sensitive graph: a permanently enabled exit cannot starve.
    moving = dict(seed=0, graph=[[(0, 0), (1, 3)], [(1, 0)]],
                  mode="Terminal", initial=[0], p=2, q=1, fair=[], neg=0)
    for mode in ("Terminal", "Tlc"):
        model = dict(moving, mode=mode)
        verify(0, model, engine=ENGINE)
        a = verify_fair(0, [], model, engine=ENGINE)
        b = verify_fair(0, [(2, False)], model, engine=ENGINE)
        c = verify_fair(0, [(2, True)], model, engine=ENGINE)
        require((a[0], b[0], c[0]) == ("Violated", "Verified", "Verified"),
                "fairness did not force progress")

    # Independent finite-graph oracle for both protocol encodings. An explicit
    # Inconclusive is allowed for temporal resource/semantic limitations only;
    # a single conflicting decisive result fails the suite.
    decisive = 0
    unknown = 0
    for seed in range(64):
        model = case(seed)
        req, rows, want = build(model)
        serial = check(ENGINE, req, rows)
        batch = check(ENGINE, req, rows, "stateright/2")
        require(serial == batch, (seed, serial, batch))
        for q, got, expected in zip(req["queries"], serial, want, strict=True):
            if got == "Inconclusive":
                require(q["kind"] == "ltl", (seed, q, got))
                unknown += 1
            else:
                require(got == expected, (seed, q, got, expected))
                decisive += 1
    require(decisive > 800, ("insufficient decisive coverage", decisive, unknown))

    # Record and replay through the actual selected backend, then use the
    # frontend evidence validator. No masquerading as the Rust backend.
    with tempfile.TemporaryDirectory() as d:
        record = Path(d) / "record.json"
        env = dict(os.environ, PYTHONPATH=str(ROOT / "python"))
        env.pop("SR_RECORD", None)
        env.pop("SR_REPLAY", None)
        cmd = [sys.executable, str(ROOT / "python/channel.py"), "sanguine-tl",
               "Terminal", "4", "0"]
        result = subprocess.check_output(cmd, env=dict(env, SR_RECORD=str(record)),
                                         text=True, timeout=60)
        require(result.startswith("sanguine-tl "), "backend identity")
        data = json.loads(record.read_text())
        require(data["sanguine"]["backend"] == "sanguine-tl" and
                "tl" not in data and "upstream" not in data, "record identity")
        subprocess.run(cmd, env=dict(env, SR_REPLAY=str(record)), check=True, timeout=60)
        subprocess.run([sys.executable, str(ROOT / "tools/inspect_trace.py"), str(record)],
                       check=True, timeout=60)

    # Repeat recording and replay with the new comparison selector. The
    # upstream engine cannot decide general LTL, so agreement is inconclusive.
    with tempfile.TemporaryDirectory() as d:
        record = Path(d) / "all.json"
        env = dict(os.environ, PYTHONPATH=str(ROOT / "python"))
        env.pop("SR_RECORD", None)
        env.pop("SR_REPLAY", None)
        cmd = [sys.executable, str(ROOT / "python/channel.py"), "all",
               "Terminal", "4", "0"]
        result = subprocess.check_output(cmd, env=dict(env, SR_RECORD=str(record)),
                                         text=True, timeout=60)
        require(result.startswith("all "), "comparison identity")
        data = json.loads(record.read_text())
        require({key for key in ("tl", "upstream", "sanguine") if key in data} ==
                {"tl", "upstream", "sanguine"}, "missing comparison evidence")
        require("first Inconclusive" in result, "unsupported answer promoted")
        subprocess.run(cmd, env=dict(env, SR_REPLAY=str(record)), check=True, timeout=60)
        subprocess.run([sys.executable, str(ROOT / "tools/inspect_trace.py"), str(record)],
                       check=True, timeout=60)

    print(f"{decisive} decisive independent oracle checks, {unknown} inconclusive; "
          "fair CTL* and evidence checks passed")


if __name__ == "__main__":
    main()
