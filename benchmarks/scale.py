"""Cold single-shot tree stress runs with native Rust controls."""

from run import rss
from labs import PROGRAMS
import subprocess, time, csv, sys, os, argparse


def trial(name, cmd, backend, n):
    native = name == "rust"
    args = [*cmd, str(n)] if native else [*cmd, "stress", backend, str(n)]
    start = time.monotonic()
    peak = 0
    with subprocess.Popen(args, text=True, stdout=-1) as p:
        while p.poll() is None:
            peak = max(peak, rss(p.pid)[0])
            if time.monotonic() - start > 360:
                p.kill()
                raise TimeoutError(args)
            time.sleep(0.005)
        elapsed = time.monotonic() - start
        out = p.stdout.read().strip()
        target = (
            f"{n} Verified"
            if native
            else f"{n} Terminal {n} {n-1+(n+1)//2} {n.bit_length()-1} safe=Verified"
        )
        if p.returncode or out != target:
            raise RuntimeError((args, out, target))
    return round(elapsed * 1000, 2), (peak or "") if elapsed >= 0.015 else ""


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--sizes", nargs="+", type=int, default=[1000, 10000, 100000, 1000000]
    )
    ap.add_argument(
        "--backends",
        nargs="+",
        choices=["stateright", "stateright-tl"],
        default=["stateright-tl", "stateright"],
    )
    args = ap.parse_args()
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(["backend", "states", "language", "wall_ms", "sampled_peak_KiB"])
    for b in args.backends:
        base = "engine" if b == "stateright-tl" else "engine-upstream"
        for n in args.sizes:
            for lang, cmd in {
                "rust": [base + "/target/release/examples/tree"],
                **PROGRAMS,
            }.items():
                w.writerow([b, n, lang, *trial(lang, cmd, b, n)])
                sys.stdout.flush()
