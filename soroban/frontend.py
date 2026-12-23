"""Explore bounded Soroban call histories using a local native or Wasm worker."""

from dataclasses import dataclass
import subprocess

import stateright as sr


@dataclass(frozen=True)
class State:
    calls: tuple[str, ...]
    value: int


def model(worker, actions, depth, *, wasm=None, read="read"):
    """Worker argv is the complete history. Its stdout is one integer observation."""
    command = [worker]
    if wasm is not None:
        command.extend(["--wasm", wasm, read])
    elif read != "read":
        raise ValueError("custom observer requires Wasm")
    actions = tuple(actions)
    if type(depth) is not int or depth < 0:
        raise ValueError("expected a nonnegative integer depth")
    if (not actions or not all(isinstance(a, str) and a and a != "--wasm" for a in actions)
            or len(set(actions)) != len(actions)):
        raise ValueError("expected unique nonempty action names")

    def observe(calls):
        result = subprocess.run(
            [*command, *calls], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30
        )
        return State(calls, int(result.stdout))

    def successors(state):
        if len(state.calls) < depth:
            for action in actions:
                yield action, observe((*state.calls, action))

    return sr.Model([observe(())], successors)
