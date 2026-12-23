"""Explore bounded Soroban call histories using a deterministic native worker."""

from dataclasses import dataclass
import subprocess

import stateright as sr


@dataclass(frozen=True)
class State:
    calls: tuple[str, ...]
    value: int


def model(worker, actions, depth):
    """Worker argv is the complete history. Its stdout is one integer observation."""
    actions = tuple(actions)
    if type(depth) is not int or depth < 0:
        raise ValueError("expected a nonnegative integer depth")
    if not actions or not all(isinstance(a, str) and a for a in actions) or len(set(actions)) != len(actions):
        raise ValueError("expected unique nonempty action names")

    def observe(calls):
        result = subprocess.run(
            [worker, *calls], check=True, stdout=subprocess.PIPE, timeout=30
        )
        return State(calls, int(result.stdout))

    def successors(state):
        if len(state.calls) < depth:
            for action in actions:
                yield action, observe((*state.calls, action))

    return sr.Model([observe(())], successors)
