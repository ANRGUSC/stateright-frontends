"""Record a trusted existing model-checking command and its exit status."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def emit(log, stage, status, data, backend='orchestrator'):
    event = {"format": "modelcheck-run/1", "time_ms": int(time.time()*1000),
             "backend": backend, "process": os.getpid(), "stage": stage,
             "status": status, "data": data}
    with log.open("ab") as f:
        f.write((json.dumps(event) + "\n").encode())


def import_solver_reports(log, report, offset=0):
    # Read only complete lines. The symbolic branch uses a separate diagnostic
    # stream: its records have no query index unless the producer adds one.
    if not report.exists():
        return offset
    with report.open("rb") as f:
        f.seek(offset)
        while True:
            start = f.tell()
            line = f.readline()
            if not line or not line.endswith(b"\n"):
                return start
            try:
                r = json.loads(line)
            except (ValueError, UnicodeDecodeError):
                emit(log, "solver", "result", {"status": "unreadable diagnostic", "source": "SR_SYMBOLIC_REPORT"}, backend="stateright-tl")
                continue
            if not isinstance(r, dict):
                continue
            data = {"solver": r.get("backend"), "policy": r.get("policy"),
                    "status": r.get("status"), "elapsed_us": r.get("us"),
                    "source": "SR_SYMBOLIC_REPORT"}
            if type(r.get("query_index")) is int and r["query_index"] >= 0:
                data["query_index"] = r["query_index"]
            emit(log, "solver", "result", data, backend="stateright-tl")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--log", required=True, type=Path)
    p.add_argument("--record", type=Path, help="Optional full SR_RECORD evidence (potentially large)")
    p.add_argument("--repo", help="Verified target repository, if known")
    p.add_argument("--revision", help="Verified target revision, if known")
    p.add_argument("--harness", help="Description of the already prepared model, if available")
    p.add_argument("--context", type=Path, help="Optional model-context/1 JSON describing semantics, assumptions and provenance")
    p.add_argument("--frontend", help="Actual language/frontends adapter, if known")
    p.add_argument("--model-kind", help="Handwritten, implementation-derived, executable code harness, etc.")
    p.add_argument("--symbolic-report", type=Path, help="Fresh symbolic diagnostic path (default: <log>.symbolic.jsonl)")
    p.add_argument("--export", type=Path, help="Save a self-contained offline inspector after the run")
    p.add_argument("--export-fragment", action="store_true", help="Generate an embeddable HTML fragment instead of a standalone page")
    p.add_argument("command", nargs=argparse.REMAINDER)
    a = p.parse_args()
    cmd = a.command[1:] if a.command[:1] == ["--"] else a.command
    if not cmd:
        p.error("provide a trusted command after --")
    if a.log.exists():
        p.error("choose a fresh log path, or invoke the checker directly with SR_RUN_LOG for a prestarted orchestrator journal")
    if a.record and a.record.exists():
        p.error("choose a fresh evidence path")
    if a.export and (a.export.exists() or a.export.resolve() in {a.log.resolve(), a.record.resolve() if a.record else None}):
        p.error("choose a fresh, distinct export path")
    if a.export_fragment and not a.export:
        p.error("--export-fragment requires --export")
    solver_report = a.symbolic_report or a.log.with_name(a.log.name + ".symbolic.jsonl")
    if solver_report.exists() or solver_report.resolve() in {a.log.resolve(), a.record.resolve() if a.record else None, a.export.resolve() if a.export else None}:
        p.error("choose a fresh, distinct symbolic diagnostic path")
    context = None
    if a.context:
        try:
            context = json.loads(a.context.read_text())
            if not isinstance(context, dict) or context.get("format") != "model-context/1":
                raise ValueError("expected model-context/1")
        except (ValueError, OSError) as exc:
            p.error(f"invalid model context: {exc}")
    # User-provided metadata is labeled supplied, not certified by the wrapper.
    if a.repo or a.revision:
        emit(a.log, "repository", "done", {"repository": a.repo, "revision": a.revision, "provenance": "supplied context"})
    if a.harness or context or a.frontend or a.model_kind:
        emit(a.log, "harness", "done", {"description": a.harness, "frontend": a.frontend,
             "model_kind": a.model_kind, "model_context": context, "provenance": "supplied context"})
    emit(a.log, "dispatch", "running", {"description": "Trusted command started"})
    env = dict(os.environ, SR_RUN_LOG=str(a.log.resolve()), SR_SYMBOLIC_REPORT=str(solver_report.resolve()))
    if a.record:
        env["SR_RECORD"] = str(a.record.resolve())
    try:
        with subprocess.Popen(cmd, env=env) as proc:
            offset = 0
            try:
                while True:
                    offset = import_solver_reports(a.log, solver_report, offset)
                    try:
                        status = proc.wait(timeout=0.2)
                        break
                    except subprocess.TimeoutExpired:
                        pass
            except KeyboardInterrupt:
                proc.kill()
                proc.wait()
                raise
            import_solver_reports(a.log, solver_report, offset)
    except OSError as exc:
        emit(a.log, "complete", "error", {"error": str(exc)})
        raise
    except KeyboardInterrupt:
        emit(a.log, "complete", "error", {"error": "Interrupted"})
        raise
    emit(a.log, "complete", "done" if status == 0 else "error", {"exit_code": status})
    if a.export:
        from export import export
        try:
            cap = 1_000_000 if a.export_fragment else 64*1024*1024
            record = a.record if a.record and a.record.exists() and a.record.stat().st_size < cap else None
            if a.record and record is None:
                print("Inspector export uses the bounded journal; full recording unavailable or too large", file=sys.stderr)
            rendered = export(a.log, record, a.context, a.export_fragment)
            if len(rendered.encode()) > cap and record:
                print("Inspector export uses the bounded journal to stay within the size limit", file=sys.stderr)
                rendered = export(a.log, None, a.context, a.export_fragment)
            if len(rendered.encode()) > cap:
                raise ValueError("journal export too large; use the live server or an explicit larger standalone export")
            a.export.write_text(rendered)
            print(f"Saved inspector: {a.export}", file=sys.stderr)
        except (OSError, ValueError) as exc:
            print(f"Inspector export failed; raw journal retained: {exc}", file=sys.stderr)
    return status if status >= 0 else 128-status


if __name__ == "__main__":
    raise SystemExit(main())
