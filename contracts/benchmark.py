"""Run pinned third-party harnesses and compare coverage to the reviewed inventory."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = {
    "solidity": ["node", "evm/generate.js", "benchmark"],
    "soroban": ["bash", "soroban/upstream.sh"],
    "move": ["bash", "move/upstream.sh"],
}


def validate(rows, inventory):
    seen, sources = set(), set()
    for row in rows:
        suite = row["suite"]
        for key in ("id", "source"):
            if not isinstance(row[key], str) or not row[key].strip():
                raise ValueError(f"missing {key}")
        identity = (suite, row["id"])
        source = (suite, row["source"])
        if identity in seen or source in sources:
            raise ValueError(f"duplicate contract {identity}")
        seen.add(identity)
        sources.add(source)
        if not all(row[key] is True for key in ("generated", "executed", "replayed")):
            raise ValueError(f"incomplete execution {identity}")
        if type(row["histories"]) is not int or row["histories"] < 2:
            raise ValueError(f"empty exploration {identity}")
    expected = {(suite, name) for suite in inventory for name in inventory[suite]}
    if expected != seen:
        raise ValueError(f"inventory changed {expected ^ seen}")
    solidity = [r for r in rows if r["suite"] == "solidity"]
    if solidity:
        for row in solidity:
            if row["generatedWithoutHints"] is not True:
                raise ValueError(f"ABI generation required hints for {row['id']}")
            default = row["methodSelection"] is None and row["fundingHint"] is False
            if row["executedWithoutHints"] is not default:
                raise ValueError(f"inconsistent hint metadata for {row['id']}")
        if sum(r["executedWithoutHints"] for r in solidity) < 27:
            raise ValueError("fewer than 27 Solidity contracts ran with defaults")
    if len(seen) < 25:
        raise ValueError("need at least 25 distinct contracts")


def run():
    rows = []
    seconds = {}
    env = dict(os.environ, PYTHONPATH=str(ROOT / "python"))
    for suite, cmd in COMMANDS.items():
        start = time.monotonic()
        result = subprocess.run(cmd, cwd=ROOT, env=env, text=True, stdout=subprocess.PIPE)
        print(result.stdout, end="", flush=True)
        result.check_returncode()
        for line in result.stdout.splitlines():
            if line.startswith("{"):
                rows.append({**json.loads(line), "suite": suite})
        seconds[suite] = round(time.monotonic() - start, 2)
    output = Path(sys.argv[1] if len(sys.argv) > 1 else "benchmark-results.json")
    output.write_text(json.dumps(dict(seconds=seconds, contracts=rows), indent=2) + "\n")
    validate(rows, json.loads(Path(__file__).with_name("inventory.json").read_text()))
    print(f"{len(rows)} contracts generated, executed and replayed, including build time {seconds}")


if __name__ == "__main__":
    run()
