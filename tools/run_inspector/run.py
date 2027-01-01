"""Record a trusted existing model-checking command and its exit status."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time


def emit(log, stage, status, data):
    event = {"format": "modelcheck-run/1", "time_ms": int(time.time()*1000),
             "backend": "orchestrator", "process": os.getpid(), "stage": stage,
             "status": status, "data": data}
    with log.open("ab") as f:
        f.write((json.dumps(event) + "\n").encode())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--log", required=True, type=Path)
    p.add_argument("--record", type=Path, help="Optional full SR_RECORD evidence (potentially large)")
    p.add_argument("--repo", help="Verified target repository, if known")
    p.add_argument("--revision", help="Verified target revision, if known")
    p.add_argument("--harness", help="Description of the already prepared model, if available")
    p.add_argument("command", nargs=argparse.REMAINDER)
    a = p.parse_args()
    cmd = a.command[1:] if a.command[:1] == ["--"] else a.command
    if not cmd:
        p.error("provide a trusted command after --")
    if a.log.exists():
        p.error("choose a fresh log path, or invoke the checker directly with SR_RUN_LOG for a prestarted orchestrator journal")
    if a.record and a.record.exists():
        p.error("choose a fresh evidence path")
    # User-provided metadata is labeled supplied, not certified by the wrapper.
    if a.repo or a.revision:
        emit(a.log, "repository", "done", {"repository": a.repo, "revision": a.revision, "provenance": "supplied context"})
    if a.harness:
        emit(a.log, "harness", "done", {"description": a.harness, "provenance": "supplied context"})
    emit(a.log, "dispatch", "running", {"description": "Trusted command started"})
    env = dict(os.environ, SR_RUN_LOG=str(a.log.resolve()))
    if a.record:
        env["SR_RECORD"] = str(a.record.resolve())
    try:
        status = subprocess.call(cmd, env=env)
    except OSError as exc:
        emit(a.log, "complete", "error", {"error": str(exc)})
        raise
    except KeyboardInterrupt:
        emit(a.log, "complete", "error", {"error": "Interrupted"})
        raise
    emit(a.log, "complete", "done" if status == 0 else "error", {"exit_code": status})
    return status if status >= 0 else 128-status


if __name__ == "__main__":
    raise SystemExit(main())
