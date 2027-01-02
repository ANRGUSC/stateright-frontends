"""Run from the checkout root with the optional frontend toolchains installed."""
import csv
import json
import os
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

channel = " stateright-tl Terminal 2 0"
commands = {
    "Go": "bin/channel" + channel,
    "C": "c/channel" + channel,
    "C++": "cpp/channel" + channel,
    "Java": "java -cp bin:bin/gson.jar Channel" + channel,
    "Python": "python3 python/channel.py" + channel,
    "asyncio": "python3 tests/symbolic/async_case.py",
    "JavaScript": "node javascript/channel.js" + channel,
    "TypeScript": "node javascript/build/retry.js",
    "Blood": "bin/channel-blood" + channel,
    "Rattle": "python3 rattle/channel.py" + channel,
    "Quint": "node quint/check.mjs quint/channel.qnt --invariant safe --reachable done --backend stateright-tl",
    "Solidity": "node evm/counter.js stateright-tl",
    "Soroban": "python3 soroban/counter.py stateright-tl",
    "Aptos": "python3 move/counter.py stateright-tl",
    "Sui": "python3 tests/symbolic/sui_case.py",
    "TLA+": "stateright-tla --max-states 100 tests/symbolic/Counter.tla",
    "wide-Quint": "node quint/check.mjs tests/symbolic/wide.qnt --invariant safe --backend stateright-tl",
    "wide-TLA+": "stateright-tla --max-states 600 tests/symbolic/Wide.tla",
    "wide": "python3 tests/symbolic/wide.py",
}


def run(name, reps, output):
    reference = None
    modes = ["off", "auto", "manyan"]
    if name.startswith("wide"):
        modes += ["one_cpu", "low_memory", "z3"]
    for trial in range(reps):
        random.Random(17 + trial).shuffle(modes)
        for mode in modes:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp, "report")
                env = dict(os.environ, SR_SYMBOLIC_REPORT=str(path), SR_SYMBOLIC=mode)
                if mode in ("one_cpu", "low_memory"):
                    env["SR_SYMBOLIC"] = "auto"
                    env["SRTL_CPUS" if mode == "one_cpu" else "SRTL_MEMORY_MIB"] = "1"
                start = time.perf_counter_ns()
                p = subprocess.run(commands[name].split(), text=True, capture_output=True,
                                   timeout=480, env=env)
                elapsed = (time.perf_counter_ns() - start) / 1e6
                assert p.returncode == 0, (name, mode, p.stderr[-800:], p.stdout[-500:])
                assert p.stdout.strip()
                if reference is None:
                    reference = p.stdout
                assert p.stdout == reference, (name, mode, p.stdout, reference)
                events = [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []
                assert bool(events) == (mode != "off"), (name, mode, events)
                if mode in ("manyan", "z3"):
                    assert all(e["backend"].lower() == mode for e in events), (name, events)
                if mode == "one_cpu":
                    assert events[0]["backend"] == "Spock", events
                if mode == "low_memory":
                    assert all(e["backend"] == "Manyan" for e in events), events
                output.writerow([name, mode, trial, round(elapsed, 3),
                                 ",".join(e["backend"] for e in events),
                                 ",".join(e["status"] for e in events)])
                sys.stdout.flush()


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["client", "mode", "trial", "wall_ms", "backends", "results"])
    for key in sys.argv[1:] or commands:
        run(key, int(os.getenv("REPS", "3")), writer)
