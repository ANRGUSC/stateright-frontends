"""Compile the instrumented upstream lib tests once; report native test binary."""
import argparse
import json
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    subprocess.run(["python3", str(Path(__file__).with_name("prepare.py")), str(args.checkout)],
                   check=True)
    cmd = ["cargo", "test", "--locked", "-p", "tokenspeed-control", "--lib",
           "--no-run", "--message-format=json"]
    proc = subprocess.Popen(cmd, cwd=args.checkout / "tokenspeed-engine",
                            stdout=subprocess.PIPE, text=True)
    executables = set()
    for line in proc.stdout:
        try:
            record = json.loads(line)
        except ValueError:
            print(line.rstrip())
            continue
        if record.get("reason") == "compiler-message":
            rendered = record.get("message", {}).get("rendered")
            if rendered:
                print(rendered, end="")
        if (record.get("reason") == "compiler-artifact"
                and record.get("target", {}).get("name") == "ts_control"
                and record.get("profile", {}).get("test")
                and record.get("executable")):
            executables.add(record["executable"])
    if proc.wait():
        raise SystemExit("Native cargo build failed")
    if len(executables) != 1:
        raise SystemExit(f"Expected one native test executable, got {executables}")
    path = Path(executables.pop()).resolve(strict=True)
    tests = subprocess.check_output([str(path), "--list", "--ignored"], text=True)
    if "peer::push::srtl_pilot::srtl_schedule: test" not in tests:
        raise SystemExit(f"Native oracle missing from test list: {tests}")
    args.out.write_text(str(path) + "\n")
    print(f"Native oracle: {path}")


if __name__ == "__main__":
    main()
