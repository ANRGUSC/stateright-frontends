"""Install the files of a release as a new user would, then check all six languages.

Usage: python3 tests/packages.py DIST_DIR [--commit SHA] [--evidence FILE]

DIST_DIR holds the engine ZIP for this system and the language packages. All
installation happens in a temporary directory, with a new home directory and an
environment that names no path in the checkout. The checkout supplies only the
expected answers and, for Python, JavaScript and Java, whose packages contain no
examples, the channel program that the user would write.
"""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from zipfile import ZipFile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
from bundle import ENGINES, SUFFIX, zip_name
from conformance import BACKENDS, CASES, MODES, NAMES, validate

LANGUAGES = ("go", "c", "cpp", "java", "python", "javascript")
MAC = platform.system() == "Darwin"
# Only what a clean machine has. HOME, PATH and temporary paths are set below.
KEEP = """SYSTEMROOT SYSTEMDRIVE WINDIR COMSPEC PATHEXT PROGRAMDATA PROGRAMFILES
PROCESSOR_ARCHITECTURE NUMBER_OF_PROCESSORS LANG MSYSTEM JAVA_HOME JAVA_TOOL_OPTIONS
HTTP_PROXY HTTPS_PROXY NO_PROXY SSL_CERT_FILE PIP_CERT NODE_EXTRA_CA_CERTS""".split()
POM = """<project>
  <modelVersion>4.0.0</modelVersion>
  <groupId>example.org</groupId><artifactId>consumer</artifactId><version>1</version>
  <dependencies>
    <dependency>
      <groupId>org.anrgusc</groupId><artifactId>stateright</artifactId><version>{}</version>
    </dependency>
  </dependencies>
</project>
"""


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


class Machine:
    """A temporary home directory whose processes cannot see the checkout."""

    def __init__(self, base, dist, version):
        self.base, self.dist, self.version = base, dist, version
        self.engines = base / "engines"
        home = base / "home"
        for d in (self.engines, home, base / "tmp"):
            d.mkdir()
        self.env = {k: v for k, v in os.environ.items() if k.upper() in KEEP}
        self.env.update(dict.fromkeys(["HOME", "USERPROFILE"], str(home)))
        self.env.update(dict.fromkeys(["APPDATA", "LOCALAPPDATA"], str(home / "app")))
        self.env.update(dict.fromkeys(["TMPDIR", "TEMP", "TMP"], str(base / "tmp")))
        # Java ignores HOME. Neither Maven's repository nor its settings may leak in.
        self.env["MAVEN_OPTS"] = f"-Duser.home={home}"
        self.env["GOTOOLCHAIN"] = "local"
        path = [d for d in os.environ["PATH"].split(os.pathsep) if d]
        outside = [
            d for d in path if root not in [(p := Path(d).resolve()), *p.parents]
        ]
        self.env["PATH"] = os.pathsep.join([str(self.engines), *outside])
        leaks = [k for k, v in self.env.items() if str(root) in v]
        require(not leaks, f"The checkout leaks into the environment through {leaks}")

    def which(self, command):
        found = shutil.which(str(command), path=self.env["PATH"])
        require(found, f"{command} is not on PATH")
        return found

    def run(self, *command, cwd=None, timeout=900):
        done = subprocess.run(
            [self.which(command[0]), *map(str, command[1:])],
            cwd=cwd or self.base,
            env=self.env,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        require(
            not done.returncode,
            f"{' '.join(map(str, command))} exited with {done.returncode}\n"
            + (done.stdout + done.stderr)[-6000:],
        )
        return done.stdout.strip() or done.stderr.strip()

    def directory(self, name):
        path = self.base / name
        path.mkdir()
        return path

    def unpack(self, language):
        path = self.directory(language)
        with tarfile.open(
            self.dist / f"stateright-{language}-{self.version}.tar.gz"
        ) as tar:
            tar.extractall(path, filter="data")
        return path

    def install_engines(self):
        with ZipFile(self.dist / zip_name()) as bundle:
            bundle.extractall(self.engines)
            # Python drops the modes that unzip restores.
            modes = {x.filename: x.external_attr >> 16 for x in bundle.infolist()}
        plain = [n for n in ENGINES if not SUFFIX and modes[n] & 0o111 != 0o111]
        require(not plain, f"Not marked as executable in the ZIP: {plain}")
        for name in ENGINES:
            path = self.engines / (name + SUFFIX)
            path.chmod(0o755)
            found = Path(self.which(name)).resolve()
            require(found == path.resolve(), f"PATH finds {found}, not {path}")
        return {name: digest(self.engines / (name + SUFFIX)) for name in ENGINES}

    # Each method below installs one package and returns the channel's command.

    def native(self, language, compiler, standard, source):
        bundle, prefix = self.unpack(language), self.base / f"{language}-prefix"
        config = lambda *a: self.run("pkg-config", *a, "json-c").split() if MAC else []
        compile_flags = config("--cflags")
        self.run(
            *("make", "-C", language, "install", f"PREFIX={prefix.as_posix()}"),
            *([f"CPPFLAGS={' '.join(compile_flags)}"] if MAC else []),
            cwd=bundle,
        )
        # Beside its source, the program would find the header without an install.
        user = self.directory(f"{language}-user")
        shutil.copy(bundle / language / source, user)
        program = user / f"channel{SUFFIX}"
        self.run(
            *(compiler, f"-std={standard}", f"-I{prefix / 'include'}", *compile_flags),
            *(user / source, f"-L{prefix / 'lib'}", "-lstateright"),
            *(config("--libs") or ["-ljson-c"]),
            *("-o", program),
        )
        return [program]

    def c(self):
        return self.native("c", "cc", "c11", "channel.c")

    def cpp(self):
        return self.native("cpp", "c++", "c++17", "channel.cpp")

    def go(self):
        module = "github.com/ANRGUSC/stateright-frontends/go"
        library = self.unpack("go") / "go"
        user = self.directory("go-user")
        shutil.copy(library / "examples/channel/main.go", user)
        self.run("go", "mod", "init", "example.org/consumer", cwd=user)
        self.run(
            "go", "mod", "edit", f"-replace={module}={library.as_posix()}", cwd=user
        )
        self.run("go", "mod", "tidy", cwd=user)
        found = self.run("go", "list", "-m", "-f", "{{.Dir}}", module, cwd=user)
        require(Path(found).resolve() == library.resolve(), f"Go resolved {found}")
        self.run("go", "build", "-o", f"channel{SUFFIX}", ".", cwd=user)
        return [user / f"channel{SUFFIX}"]

    def python(self):
        user = self.directory("python-user")
        shutil.copy(root / "python/channel.py", user)
        self.run(sys.executable, "-m", "venv", user / "venv")
        python = user / "venv" / ("Scripts" if SUFFIX else "bin") / f"python{SUFFIX}"
        wheel = f"stateright_frontends-{self.version}-py3-none-any.whl"
        self.run(python, "-m", "pip", "install", self.dist / wheel)
        found = self.run(
            python, "-c", "import stateright; print(stateright.__file__)", cwd=user
        )
        require(
            user / "venv" in Path(found).resolve().parents, f"Python imported {found}"
        )
        return [python, user / "channel.py"]

    def javascript(self):
        user = self.directory("javascript-user")
        shutil.copy(root / "javascript/channel.js", user / "channel.mjs")
        tarball = self.dist / f"anrgusc-stateright-{self.version}.tgz"
        self.run("npm", "install", "--no-audit", "--no-fund", tarball, cwd=user)
        return ["node", user / "channel.mjs"]

    def java(self):
        user, name = self.directory("java-user"), f"stateright-{self.version}"
        shutil.copy(root / "java/Channel.java", user)
        for suffix in ("jar", "pom"):
            shutil.copy(self.dist / f"{name}.{suffix}", user)
        self.run(
            *("mvn", "--batch-mode", "install:install-file"),
            *(f"-Dfile={name}.jar", f"-DpomFile={name}.pom"),
            cwd=user,
        )
        (user / "pom.xml").write_text(POM.format(self.version))
        self.run(
            *("mvn", "--batch-mode", "-Dmdep.outputFile=classpath"),
            "org.apache.maven.plugins:maven-dependency-plugin:3.8.1:build-classpath",
            cwd=user,
        )
        classpath = (user / "classpath").read_text().strip()
        installed = [
            p for p in classpath.split(os.pathsep) if p.endswith(f"{name}.jar")
        ]
        require(
            len(installed) == 1
            and self.base in Path(installed[0]).resolve().parents
            and digest(installed[0]) == digest(self.dist / f"{name}.jar"),
            f"Maven resolved {classpath}",
        )
        self.run("javac", "-cp", classpath, "-d", "classes", "Channel.java", cwd=user)
        return [
            "java",
            "-cp",
            os.pathsep.join([str(user / "classes"), classpath]),
            "Channel",
        ]


def check_files(dist, version, commit):
    """Require every package, matching checksums and one source commit."""
    sources = [f"stateright-{x}-{version}.tar.gz" for x in ("c", "cpp", "go")]
    names = [
        zip_name(),
        f"stateright_frontends-{version}-py3-none-any.whl",
        f"anrgusc-stateright-{version}.tgz",
        f"stateright-{version}.jar",
        f"stateright-{version}.pom",
        *sources,
    ]
    missing = [name for name in names if not (dist / name).is_file()]
    require(not missing, f"Missing packages: {missing}")
    hashes = {name: digest(dist / name) for name in names}
    sums = dist / "SHA256SUMS"
    if sums.exists():
        lines = [line.split(maxsplit=1) for line in sums.read_text().splitlines()]
        listed = {name.lstrip("*"): value for value, name in lines}
        wrong = [name for name in names if listed.get(name) != hashes[name]]
        require(not wrong, f"SHA256SUMS does not match {wrong}")
    commits = set()
    for name in sources:  # git archive records the commit.
        with tarfile.open(dist / name) as tar:
            commits.add(tar.pax_headers.get("comment"))
    require(len(commits) == 1 and None not in commits, f"Mixed commits: {commits}")
    built = commits.pop()
    require(commit in (None, built), f"Packages are from {built}, not {commit}")
    return hashes, sums.exists(), built


def check_without_engines(machine, command):
    """A client that answers without an engine would make every verdict worthless."""
    env = dict(machine.env)
    machine.env["PATH"] = os.pathsep.join(env["PATH"].split(os.pathsep)[1:])
    try:
        machine.run(*command, BACKENDS[0], MODES[0], *CASES[0], timeout=60)
    except RuntimeError:
        return
    finally:
        machine.env = env
    raise RuntimeError("The client answers without an engine")


def check_language(machine, language):
    command, results = getattr(machine, language)(), []
    check_without_engines(machine, command)
    for backend in BACKENDS:
        for mode in MODES:
            for packets, limit in CASES:
                output = machine.run(
                    *command,
                    backend,
                    mode,
                    packets,
                    limit,
                    cwd=machine.base,
                    timeout=60,
                )
                try:
                    verdicts = validate(output, backend, mode, packets, limit)
                except Exception as e:
                    where = (language, backend, mode, packets, limit)
                    raise RuntimeError(
                        f"Wrong answer from {where}: {e}\n{output}"
                    ) from e
                results.append(
                    dict(
                        language=language,
                        backend=backend,
                        mode=mode,
                        packets=packets,
                        state_bound=limit,
                        verdicts=dict(zip(NAMES, verdicts, strict=True)),
                    )
                )
    return results


def toolchains(machine):
    commands = dict(
        go="go version",
        cc="cc --version",
        cxx="c++ --version",
        make="make --version",
        json_c="pkg-config --modversion json-c",
        java="java -version",
        javac="javac -version",
        maven="mvn --version",
        node="node --version",
        npm="npm --version",
    )
    found = {"python": platform.python_version()}
    for name, command in commands.items():
        lines = machine.run(*command.split()).splitlines()
        found[name] = next(x for x in lines if not x.startswith("Picked up"))
    return found


def main():
    require(__debug__, "The expected answers are assertions. Run without -O.")
    parser = argparse.ArgumentParser()
    parser.add_argument("dist", type=Path)
    parser.add_argument(
        "--commit", help="fail unless the packages come from this commit"
    )
    parser.add_argument("--evidence", type=Path, default="install-evidence.json")
    args = parser.parse_args()
    dist, version = args.dist.resolve(), (root / "VERSION").read_text().strip()
    evidence = dict(version=version, os=platform.platform(), machine=platform.machine())
    evidence["runner"] = {
        k: os.environ[k]
        for k in ("ImageOS", "ImageVersion", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")
        if k in os.environ
    }
    results, failures = [], {}
    try:
        hashes, checked, commit = check_files(dist, version, args.commit)
        evidence.update(commit=commit, packages=hashes, checksums_file_checked=checked)
        evidence["examples_from_checkout"] = {
            f: digest(root / f)
            for f in ("python/channel.py", "javascript/channel.js", "java/Channel.java")
        }
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            machine = Machine(Path(d).resolve(), dist, version)
            evidence["executables"] = machine.install_engines()
            evidence["toolchains"] = toolchains(machine)
            for language in LANGUAGES:
                try:
                    results += check_language(machine, language)
                except Exception as e:
                    failures[language] = f"{type(e).__name__}: {e}"
    except Exception as e:
        failures["setup"] = f"{type(e).__name__}: {e}"

    print(f"{'':12}" + "".join(f"{b + ' ' + m:>24}" for b in BACKENDS for m in MODES))
    for language in LANGUAGES:
        row = f"{language:12}"
        for backend in BACKENDS:
            for mode in MODES:
                key = (language, backend, mode)
                cells = [
                    r
                    for r in results
                    if (r["language"], r["backend"], r["mode"]) == key
                ]
                count = sum(len(r["verdicts"]) for r in cells)
                if count != len(CASES) * len(NAMES) and "setup" not in failures:
                    failures.setdefault(language, "Incomplete results")
                row += f"{f'{count}/{len(CASES) * len(NAMES)}':>24}"
        print(row)
    evidence.update(passed=not failures, failures=failures, results=results)
    args.evidence.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    for name, reason in failures.items():
        print(f"FAILED {name}: {reason}", file=sys.stderr)
    print(
        f"{sum(len(r['verdicts']) for r in results)} verdicts match on {evidence['os']}"
    )
    sys.exit(bool(failures))


if __name__ == "__main__":
    main()
