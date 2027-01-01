"""Append observed repository/harness stages from any model-building workflow."""
import argparse
import json
import os
import time
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log", type=Path)
    p.add_argument("stage", choices=["repository", "harness", "properties", "explore", "dispatch", "check", "evidence", "complete"])
    p.add_argument("status", choices=["queued", "running", "done", "inconclusive", "error", "result"])
    p.add_argument("--backend", default="orchestrator")
    p.add_argument("--data", default="{}", help="JSON object containing observed details (no secrets)")
    args = p.parse_args()
    data = json.loads(args.data)
    if not isinstance(data, dict):
        p.error("--data must contain a JSON object")
    e = {"format": "modelcheck-run/1", "time_ms": int(time.time()*1000), "backend": args.backend,
         "process": os.getpid(), "stage": args.stage, "status": args.status, "data": data}
    with args.log.open("ab") as f:
        f.write((json.dumps(e, separators=(",", ":")) + "\n").encode())


if __name__ == "__main__":
    main()
