"""Build a self-contained engine archive and verify it with every host runtime."""

from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import os, platform, subprocess, shutil, sys, tempfile

from notices import write_notices

root = Path.cwd()
stage = root / "bin" / "stage"
stage.mkdir(exist_ok=True, parents=True)
Path("dist").mkdir(exist_ok=True)
suffix = ".exe" if os.name == "nt" else ""
for name in ["stateright-engine", "stateright-upstream", "stateright-both", "stateright-history"]:
    package = "engine-upstream" if name == "stateright-upstream" else "engine"
    shutil.copy2(root / package / "target" / "release" / (name + suffix), stage)
os.environ["PATH"] = str(stage) + os.pathsep + os.environ["PATH"]
cp = os.pathsep.join(
    [
        "bin",
        str(
            Path.home()
            / ".m2/repository/com/google/code/gson/gson/2.13.2/gson-2.13.2.jar"
        ),
    ]
)
subprocess.run(
    [
        "javac",
        "-encoding",
        "UTF-8",
        "-cp",
        cp,
        "-d",
        "bin",
        "java/src/main/java/org/anrgusc/Stateright.java",
        "java/Lab.java",
    ],
    check=True,
)
for cmd in [[str(root / "bin" / (f + suffix))] for f in ["lab", "lab-c", "lab-cpp"]] + [
    ["java", "-cp", cp, "Lab"],
    ["python", "python/lab.py"],
    ["node", "javascript/lab.js"],
]:
    for bug in ["0", "1"]:
        line = subprocess.check_output(
            [*cmd, "commit", "both", bug], timeout=45, text=True
        )
        print(cmd[0], line.strip())
        if ("safe=" + ("Verified" if bug == "0" else "Violated")) not in line:
            raise ValueError(line)
arch = {"amd64": "x86_64", "aarch64": "arm64"}.get(
    platform.machine().lower(), platform.machine().lower()
)
system = {"Darwin": "macos"}.get(platform.system(), platform.system().lower())
archive = Path(f"dist/stateright-{system}-{arch}.zip")
with ZipFile(archive, "w", ZIP_DEFLATED) as out:
    for f in sorted(stage.glob("stateright-*")):
        out.write(f, f.name)
    for d in ["engine", "engine-upstream"]:
        out.write(d + "/Cargo.lock", d + "/Cargo.lock")
    out.write("README.md")
    out.write("LICENSE")
    write_notices(out)

# Exercise the same bytes users extract from the ZIP, not a source-tree fallback.
with tempfile.TemporaryDirectory() as directory:
    extracted = Path(directory)
    with ZipFile(archive) as bundle:
        for executable in ("stateright-engine", "stateright-upstream"):
            path = Path(bundle.extract(executable + suffix, extracted))
            if not suffix:
                path.chmod(0o755)
    env = dict(os.environ, PATH=str(extracted) + os.pathsep + os.defpath)
    subprocess.run(
        [sys.executable, str(root / "tests" / "ctlstar.py"), "--smoke"],
        cwd=extracted,
        env=env,
        timeout=90,
        check=True,
    )
