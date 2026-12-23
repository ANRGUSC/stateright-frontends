"""Require one successful report for each smart contract execution target."""
from itertools import product
from pathlib import Path
import sys


PLATFORMS = ("evm", "soroban", "aptos", "sui")
APPLICATIONS = ("escrow", "token", "auction", "multisig")


def matrix(lines):
    reports = {}
    for line in lines:
        if not line.startswith("APP "):
            continue
        _, platform, application, count = line.split()
        key = platform, application
        if key in reports or int(count) < 2:
            raise ValueError(f"invalid or duplicate application report: {line}")
        reports[key] = int(count)
    delta = set(product(PLATFORMS, APPLICATIONS)) ^ reports.keys()
    if delta:
        raise ValueError(f"missing or unexpected reports: {sorted(delta)}")
    return reports


if __name__ == "__main__":
    counts = matrix(Path(sys.argv[1]).read_text().splitlines())
    print("Confirmed histories including initial states")
    print("platform", *APPLICATIONS, "total")
    for platform in PLATFORMS:
        row = [counts[platform, app] for app in APPLICATIONS]
        print(platform, *row, sum(row))
    print(f"{len(counts)} application checks, {sum(counts.values())} histories")
