"""Extract a small deterministic transition table using Aptos Move unit tests."""
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

import stateright as sr


def _queries(size, actions):
    yield "machine::initial()", range(size)
    for state in range(size):
        for action in range(len(actions)):
            yield f"machine::step({state}, {action})", range(size + 1)


def _source(queries):
    lines = ["#[test_only]", "module 0x42::probe {", "    use 0x42::machine;"]
    for i, (call, candidates) in enumerate(queries):
        for n in candidates:
            lines.append(f"    #[test] fun sample_{i}_{n}() {{ assert!({call} == {n}, 1); }}")
    return "\n".join(lines + ["}"])


def _decode(output, queries):
    clean = re.sub(r"\x1b\[[0-9;]*m", "", output)
    rows = re.findall(
        r"(?m)^\s*\[\s*(PASS|FAIL)\s*\]\s+(?:0x0*42::)?probe::sample_(\d+)_(\d+)\s*$",
        clean,
    )
    table = {(int(i), int(n)): result for result, i, n in rows}
    expected = {(i, n) for i, (_, candidates) in enumerate(queries) for n in candidates}
    if len(rows) != len(table) or table.keys() != expected:
        raise ValueError("incomplete or unexpected Move test output")
    values = []
    for i, (call, candidates) in enumerate(queries):
        matches = [n for n in candidates if table[i, n] == "PASS"]
        if len(matches) != 1:
            raise ValueError(f"{call} has no unique in-domain result")
        values.append(matches[0])
    return values


def _run(root, queries):
    (root / "sources/probe.move").write_text(_source(queries))
    return subprocess.run(
        ["aptos", "move", "test"], cwd=root, timeout=120, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )


def machine(source, size, actions):
    """Load a pure 0x42::machine module. State IDs are 0 through size-1."""
    actions = tuple(actions)
    if len(set(actions)) != len(actions) or type(size) is not int or size <= 0 or not actions or any(
        not isinstance(a, str) or not a for a in actions
    ):
        raise ValueError("expected positive size and nonempty action labels")
    queries = list(_queries(size, actions))
    with TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "Move.toml").write_text('[package]\nname = "Explorer"\nversion = "0.0.1"\n')
        (root / "sources").mkdir()
        (root / "sources/machine.move").write_bytes(Path(source).read_bytes())
        # Wrong candidates deliberately fail. Confirm every selected result again
        # in a clean, all-passing test run before handing anything to a checker.
        run = _run(root, queries)
        try:
            values = _decode(run.stdout, queries)
        except ValueError as error:
            raise RuntimeError(f"{error}\n{run.stdout[-2000:]}") from error
        selected = [(call, [value]) for (call, _), value in zip(queries, values)]
        check = _run(root, selected)
        if check.returncode or _decode(check.stdout, selected) != values:
            raise RuntimeError(f"Move confirmation failed\n{check.stdout[-2000:]}")
    targets = iter(values[1:])
    graph = {
        state: tuple((action, n - 1) for action in actions if (n := next(targets)))
        for state in range(size)
    }
    return sr.Model([values[0]], graph.__getitem__)
