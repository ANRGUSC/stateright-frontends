"""Fault-injection checks for the three-engine comparison process."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

# Minimal fake checker. The real comparator must independently request and
# compare the row from the harness, even when one of the three peers is unsure.
PEER = r'''#!/usr/bin/env python3
import json, os, struct, sys
name = os.path.basename(sys.argv[0])
req = json.loads(sys.stdin.buffer.readline())
print(json.dumps(dict(version=req["version"], expand=0, count=1)), flush=True)
n, size, words = struct.unpack("<III", sys.stdin.buffer.read(12))
assert n == 1
assert len(sys.stdin.buffer.read(size + words * 4)) == size + words * 4
config = json.loads(os.environ["TEST_PEERS"])[name]
backend, verdict, edges = config
result = dict(verdict=verdict)
if verdict == "Inconclusive":
    result["reason"] = "test limit"
if verdict == "Violated":
    result["trace"] = dict(start=0, prefix=[], cycle=[])
print(json.dumps(dict(version=req["version"], backend=backend,
                      complete=dict(states=1, edges=edges, depth=0),
                      results=[result])), flush=True)
'''

REQ = dict(version="stateright/1", initial=[0], mode="Terminal", limits={},
           nodes=[dict(op="state", name="ok", left=0, right=0)],
           queries=[dict(kind="invariant", root=0, fair=[])])
ROW = dict(truth=[0], actions=[])


def trial(exe, tl, upstream, sanguine, want, *, mismatch=None):
    peers = {
        "stateright-engine": ["stateright-tl", tl, 1],
        "stateright-upstream": ["stateright", upstream, 1],
        "sanguine-engine": ["sanguine-tl", sanguine, 1],
    }
    if mismatch:
        key, index, value = mismatch
        peers[key][index] = value
    env = dict(os.environ, TEST_PEERS=json.dumps(peers))
    for key in ("SR_RECORD", "SR_REPLAY", "SR_CACHE_ROWS"):
        env.pop(key, None)
    with subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, env=env) as proc:
        proc.stdin.write(json.dumps(REQ) + "\n")
        proc.stdin.flush()
        for line in proc.stdout:
            msg = json.loads(line)
            if "expand" in msg:
                assert msg["expand"] == 0
                proc.stdin.write(json.dumps(ROW) + "\n")
                proc.stdin.flush()
            else:
                assert want is not None, ("unexpected final report", msg)
                assert msg["backend"] == "all"
                assert msg["results"][0]["verdict"] == want, msg
                assert msg["comparison"] == [{"stateright-tl": tl,
                                               "stateright": upstream,
                                               "sanguine-tl": sanguine}], msg
                break
        else:
            msg = None
        proc.stdin.close()
        status = proc.wait(timeout=10)
        if want is None:
            assert status != 0 and msg is None, (status, msg)
        else:
            assert status == 0 and msg is not None, (status, msg, proc.stderr.read())


def main():
    binary = shutil.which("stateright-all")
    assert binary, "build the frontend engines first"
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        exe = base / "stateright-all"
        shutil.copy2(binary, exe)
        for name in ("stateright-engine", "stateright-upstream", "sanguine-engine"):
            peer = base / name
            peer.write_text(PEER)
            peer.chmod(0o755)
        trial(exe, "Verified", "Verified", "Verified", "Verified")
        trial(exe, "Verified", "Inconclusive", "Verified", "Inconclusive")
        trial(exe, "Inconclusive", "Verified", "Violated", None)
        trial(exe, "Verified", "Inconclusive", "Violated", None)
        trial(exe, "Verified", "Violated", "Inconclusive", None)
        trial(exe, "Verified", "Verified", "Verified", None,
              mismatch=("sanguine-engine", 2, 2))
        trial(exe, "Verified", "Verified", "Verified", None,
              mismatch=("sanguine-engine", 0, "stateright-tl"))
    print("Three-engine agreement, inconclusive and disagreement controls passed.")


if __name__ == "__main__":
    main()
