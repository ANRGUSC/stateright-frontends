"""Permutation representatives with an optional finite bisimulation audit."""

from __future__ import annotations

from collections import deque
from dataclasses import astuple, replace
from itertools import permutations
from typing import Callable

from . import Model, Property, S, _name, _plan, _truth
from .faults import World


def canonical_world(world: World, interchangeable) -> World:
    """Minimize a fault World over permutations of up to six peer IDs.

    All other IDs stay fixed. App state and payloads are opaque and must not
    contain references to the permuted peers. Keep packet order unchanged.
    """
    group = tuple(interchangeable)
    if (
        len(group) > 6
        or any(type(i) is not int or not 0 <= i < len(world.peers) for i in group)
        or len(set(group)) != len(group)
    ):
        raise ValueError("supply up to six distinct, in-range peer indices")

    def renamed(order):
        ids = dict(zip(group, order))
        peers = list(world.peers)
        for old, new in ids.items():
            peers[new] = world.peers[old]

        def index(i):
            return ids.get(i, i)

        return replace(
            world,
            peers=tuple(peers),
            packets=tuple((index(a), index(b), p) for a, b, p in world.packets),
            cuts=tuple(sorted((index(a), index(b)) for a, b in world.cuts)),
            owner=index(world.owner),
            moving_to=index(world.moving_to),
            holder=index(world.holder),
        )

    return min(map(renamed, permutations(group)), key=astuple)


class Symmetry(Model[S]):
    """Normalize before state interning, without changing the original model.

    The default audit compares every reachable concrete state's observations
    and labelled successors to its representative. It checks the actual query
    and fairness atoms. Set assume_equivariant=True only when those obligations
    are established separately. A trace uses representative-local action slots.
    """

    def __init__(
        self,
        model: Model[S],
        canonical: Callable[[S], S],
        *,
        audit_states: int = 10_000,
        audit_edges: int = 100_000,
        assume_equivariant: bool = False,
    ):
        if type(assume_equivariant) is not bool:
            raise TypeError("assume_equivariant must be bool")
        if any(type(n) is not int or n < 1 for n in (audit_states, audit_edges)):
            raise ValueError("audit bounds must be positive integers")

        self.model = model
        self.canonical = canonical
        self.audit_states = audit_states
        self.audit_edges = audit_edges
        self.assume_equivariant = assume_equivariant

        def successors(s):
            for action, target in model.next(s):
                yield action, self._representative(target)

        super().__init__(
            (self._representative(s) for s in model.initial), successors, key=model.key
        )

    def _representative(self, state):
        rep = self.canonical(state)
        if self.model.key(self.canonical(rep)) != self.model.key(rep):
            raise ValueError("canonicalization is not idempotent")
        return rep

    def audit(self, *properties: Property) -> None:
        """Validate every declared observation on this finite instance."""
        _, ids, _ = _plan(properties)
        states = [(f, i) for f, i in ids.items() if f.op == "state"]
        steps = [(f, i) for f, i in ids.items() if f.op == "step"]
        seen, pending, rows = set(), deque(), {}
        edges = [0, 0]

        def enqueue(s):
            k = self.key(s)
            if k != k:
                raise ValueError("non-reflexive state key")
            if k not in seen:
                if len(seen) >= self.audit_states:
                    raise ValueError("symmetry audit state bound exceeded")
                seen.add(k)
                pending.append(s)

        def outgoing(s, reduced):
            # An empty row determines whether Terminal mode adds a stutter.
            # Synthetic stutters carry no step atoms in either engine.
            result = set()
            for action, target in self.model.next(s):
                edges[reduced] += 1
                if edges[reduced] > self.audit_edges:
                    raise ValueError("symmetry audit edge bound exceeded")
                rep = self._representative(target)
                if not reduced:
                    enqueue(target)
                label = _truth(steps, s, _name(action), rep if reduced else target)
                result.add((self.key(rep), tuple(label)))
            return result

        for s in self.model.initial:
            enqueue(s)
        while pending:
            s = pending.popleft()
            rep = self._representative(s)
            k = self.key(rep)
            if _truth(states, s) != _truth(states, rep):
                raise ValueError("symmetry changed state observations")
            if k not in rows:
                rows[k] = outgoing(rep, True)
            if outgoing(s, False) != rows[k]:
                raise ValueError("symmetry changed step observations or target classes")

    def check(self, *props: Property, **options):
        if not self.assume_equivariant:
            self.audit(*props)
        return super().check(*props, **options)
