"""Direct models. Validate every returned fault against independent Python updates."""
import csv
import json
import os
import random
import subprocess
import sys
import time


def request(n, mutant, depth):
    value = ["mod", ["add", ["state", 0], "input"], n]
    twice = ["mul", 2, value]
    if mutant:
        twice = ["if", ["eq", "input", n - 1], ["add", 1, twice], twice]
    return dict(version="stateright/arithmetic-1", initial=[0, 0], choices=n,
                next=[value, twice], depth=depth,
                bad=["lt", ["mul", 2, ["state", 0]], ["state", 1]])


def check(n, mutant, depth, mode):
    req = request(n, mutant, depth)
    env = dict(os.environ, SR_SYMBOLIC=mode)
    if mode == "sequential":
        env.update(SR_SYMBOLIC="auto", SRTL_CPUS="1")
    if mode == "low_memory":
        env.update(SR_SYMBOLIC="auto", SRTL_MEMORY_MIB="16")
    start = time.perf_counter_ns()
    result = subprocess.run(["stateright-engine"], env=env, text=True, check=True,
                            input=json.dumps(req) + "\n", capture_output=True, timeout=10)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    r = json.loads(result.stdout)
    if mutant:
        assert r["verdict"] == "violation" and len(r["inputs"]) <= depth, r
        x = y = 0
        for a in r["inputs"]:
            assert 0 <= a < n
            x = (x + a) % n
            y = 2 * x + int(a == n - 1)
        assert y > 2 * x
    else:
        assert r["verdict"] in ["proved", "safe_through"], r
    return [round(elapsed, 3), r["backend"], r["verdict"]]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["n", "mutant", "trial", "mode", "ms", "backend", "verdict"])
    rng = random.Random(42)
    for n in (16, 512, 1024):
        for mutant in (False, True):
            for i in range(int(os.getenv("REPS", "5"))):
                modes = ["auto", "bfs", "manyan", "z3", "sequential", "low_memory"]
                rng.shuffle(modes)
                for mode in modes:
                    writer.writerow([n, mutant, i, mode, *check(n, mutant, 3, mode)])
                    sys.stdout.flush()
