"""End-to-end cold process measurements. Run from the repository root on Linux."""

import argparse
import csv
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from conformance import PROGRAMS, BACKENDS, validate


def rss(pid):
    # One harness and its one direct child, even on kernels without task/*/children.
    # Inspect only numeric process IDs and parent IDs, never command lines.
    pages = 0
    engine = False
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if int(proc.name) != pid:
                parent = int((proc / "stat").read_text().rsplit(")", 1)[1].split()[1])
                if parent != pid:
                    continue
                engine = True
            pages += int((proc / "statm").read_text().split()[1])
        except (OSError, IndexError, ValueError):
            continue
    return pages * os.sysconf("SC_PAGE_SIZE") // 1024, engine


def trial(cmd, backend, n):
    start = time.perf_counter()
    peak = 0
    saw_engine = False
    with subprocess.Popen(
        [*cmd, backend, "Terminal", str(n)], stdout=subprocess.PIPE, text=True
    ) as proc:
        while proc.poll() is None:
            current, child = rss(proc.pid)
            saw_engine |= child
            peak = max(peak, current)
            if time.perf_counter() - start > 180:
                proc.kill()
                raise TimeoutError(cmd)
            time.sleep(0.002)
        seconds = time.perf_counter() - start
        out = proc.stdout.read()
        if proc.returncode:
            raise RuntimeError((cmd, proc.returncode))
    validate(out, backend, "Terminal", n, 0)
    if not saw_engine:
        raise RuntimeError("missed Rust process, increase --packets")
    return seconds, peak


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--packets", type=int, default=5000)
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    if args.packets < 1 or args.repeat < 1 or not Path("/proc/self/statm").exists():
        parser.error(
            "positive packet count and repetition count, Linux procfs required"
        )
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "language",
            "backend",
            "states",
            "edges",
            "runs",
            "median_ms",
            "max_sampled_tree_rss_KiB",
        ]
    )
    for lang, cmd in PROGRAMS.items():
        for backend in BACKENDS:
            samples = [trial(cmd, backend, args.packets) for _ in range(args.repeat)]
            writer.writerow(
                [
                    lang,
                    backend,
                    2 * args.packets + 1,
                    3 * args.packets + 1,
                    args.repeat,
                    round(statistics.median(t for t, _ in samples) * 1000, 2),
                    max(r for _, r in samples),
                ]
            )
            sys.stdout.flush()


if __name__ == "__main__":
    main()
