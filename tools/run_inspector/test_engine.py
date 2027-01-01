"""End-to-end wire regression for instrumented binaries; no language client needed."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

REQUEST = {
    "version": "stateright/1", "mode": "Terminal", "limits": {},
    "initial": [0],
    "nodes": [
        {"op": "state", "name": "safe", "left": 0, "right": 0},
        {"op": "state", "name": "done", "left": 0, "right": 0},
        {"op": "eventually", "name": "", "left": 1, "right": 0},
    ],
    "queries": [
        {"kind": "invariant", "root": 0, "fair": []},
        {"kind": "reach", "root": 1, "fair": []},
        {"kind": "ltl", "root": 2, "fair": []},
    ],
}
ROWS = [
    {"truth": [0], "actions": [{"name": "drop", "to": 0, "truth": []},
                               {"name": "deliver", "to": 1, "truth": []}]},
    {"truth": [0, 1], "actions": []},
]


def run(binary, env, request):
    with subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, env=env) as proc:
        def send(x):
            proc.stdin.write(json.dumps(x) + "\n")
            proc.stdin.flush()
        send(request)
        while True:
            msg = json.loads(proc.stdout.readline())
            if "expand" not in msg:
                break
            send(ROWS[msg["expand"]])
        proc.stdin.close()
        assert proc.wait(timeout=20) == 0
        return msg


def test(binary):
    env = dict(os.environ)
    for k in ("SR_RUN_LOG", "SR_RECORD", "SR_REPLAY", "SR_CACHE_ROWS"):
        env.pop(k, None)
    with tempfile.TemporaryDirectory() as d:
        log = Path(d) / "run.jsonl"
        base = run(binary, env, REQUEST)
        traced = run(binary, dict(env, SR_RUN_LOG=str(log)), REQUEST)
        assert traced == base, (traced, base)
        assert [x["verdict"] for x in traced["results"]] == ["Verified", "Witness", "Violated"]
        events = [json.loads(l) for l in log.read_text().splitlines()]
        assert any(e["stage"] == "explore" and "preview" in e["data"] for e in events)
        assert any(e["stage"] == "check" and e["status"] == "result" for e in events)
        assert events[-1]["stage"] == "complete"
        assert events[-1]["data"]["report"]["results"] == traced["results"]
        if traced["backend"] in ("both", "all"):
            expected = {"stateright-tl", "stateright"}
            if traced["backend"] == "all":
                expected.add("sanguine-tl")
            started = {e["data"]["checker"] for e in events
                       if e["stage"] == "dispatch" and e["status"] == "running"}
            finished = {e["backend"] for e in events if e["stage"] == "complete"}
            assert started == expected
            assert expected <= finished
        log2 = Path(d) / "bounded.jsonl"
        bounded = dict(REQUEST, limits={"states": 1})
        result = run(binary, dict(env, SR_RUN_LOG=str(log2)), bounded)
        assert "complete" not in result
        assert all(x["verdict"] == "Inconclusive" for x in result["results"])
        assert any(e["stage"] == "explore" and e["status"] == "inconclusive"
                   for e in map(json.loads, log2.read_text().splitlines()))
        print(binary.name, "unchanged report, live events and incomplete bound passed")


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        test(Path(arg).resolve())
