"""Install test-only probes and the native oracle in an exact clean checkout."""
import argparse
import hashlib
from pathlib import Path
import subprocess

REV = "6efc6e782a2ee7f674e49338a0da2849d0d861e7"
SOURCE_SHA = "97069ad90fb7e1076f75f080b5aea67587f03dc4dc8c6fcf13be900af9111adb"
SOURCE = "tokenspeed-engine/crates/ts-control/src/peer/push.rs"


def insert_once(text, needle, replacement):
    if text.count(needle) != 1:
        raise ValueError(f"Unexpected number of anchors: {needle!r}")
    return text.replace(needle, replacement, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    args = parser.parse_args()
    root = args.checkout.resolve()
    revision = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    if revision != REV:
        raise SystemExit(f"Need exact upstream revision {REV}, got {revision}")
    status = subprocess.check_output(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"], text=True)
    if status:
        raise SystemExit("Need clean tracked checkout")
    source = root / SOURCE
    if hashlib.sha256(source.read_bytes()).hexdigest() != SOURCE_SHA:
        raise SystemExit("Pinned source digest mismatch")
    module = source.with_name("srtl_pilot.rs")
    if module.exists():
        raise SystemExit("Refusing to replace existing module")
    text = source.read_text()
    text = insert_once(text, "        self.replied = true;\n",
                       "        #[cfg(test)]\n        srtl_pilot::observe_reply();\n        self.replied = true;\n")
    text = insert_once(text, "impl Drop for JobGuard {\n    fn drop(&mut self) {\n",
                       "impl Drop for JobGuard {\n    fn drop(&mut self) {\n        #[cfg(test)]\n        srtl_pilot::observe_drop();\n")
    text = insert_once(text, "#[cfg(test)]\nmod tests {\n",
                       '#[cfg(test)]\n#[path = "srtl_pilot.rs"]\nmod srtl_pilot;\n\n#[cfg(test)]\nmod tests {\n')
    module.write_bytes(Path(__file__).with_name("srtl_pilot.rs").read_bytes())
    source.write_text(text)
    print(f"Installed two observation-only #[cfg(test)] hooks at {REV}")


if __name__ == "__main__":
    main()
