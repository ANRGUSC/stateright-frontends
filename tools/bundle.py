"""Bundle the four release executables, with their notices, into an engine ZIP."""

from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import os, platform, shutil, subprocess, time

from notices import write_notices

ENGINES = (
    "stateright-engine",
    "stateright-upstream",
    "stateright-both",
    "stateright-history",
)
SUFFIX = ".exe" if os.name == "nt" else ""


def zip_name():
    machine = platform.machine().lower()
    arch = {"amd64": "x86_64", "aarch64": "arm64"}.get(machine, machine)
    system = {"Darwin": "macos"}.get(platform.system(), platform.system().lower())
    return f"stateright-{system}-{arch}.zip"


class Archive(ZipFile):
    """Date every entry by the commit, so equal inputs give an equal archive."""

    def __init__(self, *args):
        super().__init__(*args)
        epoch = os.environ.get("SOURCE_DATE_EPOCH") or subprocess.check_output(
            ["git", "log", "-1", "--format=%ct"], text=True
        )
        self.date = time.gmtime(int(epoch))[:6]

    def writestr(self, name, data, mode=0o644):
        info = ZipInfo(name, self.date)
        info.external_attr = (0o100000 | mode) << 16
        super().writestr(info, data, ZIP_DEFLATED)


def bundle(root=Path(".")):
    """Return the staged executables' directory and the archive."""
    stage = root / "bin" / "stage"
    stage.mkdir(exist_ok=True, parents=True)
    archive = root / "dist" / zip_name()
    archive.parent.mkdir(exist_ok=True)
    with Archive(archive, "w") as out:
        for name in sorted(ENGINES):
            package = "engine-upstream" if name == "stateright-upstream" else "engine"
            built = root / package / "target" / "release" / (name + SUFFIX)
            shutil.copy2(built, stage)
            out.writestr(name + SUFFIX, built.read_bytes(), 0o755)
        for f in [
            "engine/Cargo.lock",
            "engine-upstream/Cargo.lock",
            "README.md",
            "LICENSE",
        ]:
            out.writestr(f, (root / f).read_bytes())
        write_notices(out)
    return stage, archive


if __name__ == "__main__":
    print(bundle()[1])
