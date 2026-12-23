"""Observe all bounded Sui test_scenario histories, then check the resulting tree."""
from dataclasses import dataclass
from itertools import product
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

import stateright as sr


@dataclass(frozen=True)
class State:
    history: tuple[str, ...]
    value: int


def _run(root, cases):
    lines = ["#[test_only]", "module demo::probe;"]
    for i, (history, value) in enumerate(cases):
        args = ",".join(map(str, history))
        lines.append(f"#[test] fun sample_{i}() {{ assert!(demo::machine::observe(vector[{args}]) == {value}, 11); }}")
    (root / "sources/probe.move").write_text("\n".join(lines))
    # Isolate CLI configuration and suppress its first-run wallet output.
    run = subprocess.run(
        ["sui", "move", "test", "--build-env", "testnet"], cwd=root, timeout=420,
        env=dict(os.environ, SUI_CONFIG_DIR=str(root / "config")),
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    clean = re.sub(r"\x1b\[[0-9;]*m", "", run.stdout)
    passed = re.findall(r"(?m)^\s*\[\s*PASS\s*\]\s+demo::probe::sample_(\d+)\s*$", clean)
    if run.returncode or sorted(map(int, passed)) != list(range(len(cases))):
        missing = sorted(set(range(len(cases))) - set(map(int, passed)))
        raise RuntimeError(f"Sui test failure or incomplete output, first missing case IDs {missing[:8]}")


def checked_model(source, actions, depth, predict):
    """Require Sui to confirm an integer observation for every history."""
    actions = tuple(actions)
    if (type(depth) is not int or depth < 0 or not 1 <= len(actions) <= 256
            or not all(isinstance(a, str) and a for a in actions)
            or len(set(actions)) != len(actions)):
        raise ValueError("expected nonnegative depth and unique action names")
    cases, states = [], {}
    for length in range(depth + 1):
        for ids in product(range(len(actions)), repeat=length):
            history = tuple(actions[i] for i in ids)
            value = predict(history)
            if type(value) is not int or not 0 <= value < 2**64:
                raise ValueError("expected u64 observation")
            cases.append((ids, value))
            states[history] = State(history, value)
    with TemporaryDirectory() as temp:
        root = Path(temp)
        (root / "Move.toml").write_bytes(Path(__file__).with_name("Move.toml").read_bytes())
        (root / "sources").mkdir()
        (root / "sources/machine.move").write_bytes(Path(source).read_bytes())
        _run(root, cases)

    def successors(state):
        if len(state.history) < depth:
            for action in actions:
                yield action, states[state.history + (action,)]

    return sr.Model([states[()]], successors)
