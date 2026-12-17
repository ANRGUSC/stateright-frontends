"""Deterministic environment steps for bounded campaigns. See docs/faults.md."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, replace

from . import Model


@dataclass(frozen=True)
class Peer:
    mode: str = "running"
    cache: str = ""
    disk: str = ""
    token: int = 0
    member: bool = True
    version: int = 1
    clock: int = 0


@dataclass(frozen=True)
class World:
    peers: tuple[Peer, ...]
    packets: tuple[tuple[int, int, str], ...] = ()
    cuts: tuple[tuple[int, int], ...] = ()
    owner: int = 0
    moving_to: int | None = None
    holder: int | None = None
    epoch: int = 0
    # One non-idempotent client request, retaining its ID across retry.
    pending: str | None = None
    timed_out: bool = False

    @classmethod
    def initial(cls, count):
        if type(count) is not int or count < 1:
            raise ValueError("expected positive peer count")
        return cls((Peer(),) * count)

    def step(self, command):
        """Return a fresh snapshot, None for a disabled step, or raise on bad input."""
        if not isinstance(command, (tuple, list)) or not command:
            raise ValueError("expected command array")
        op, *args = command
        # p = peer, i = queue index, s = nonempty string, d = signed clock delta.
        sig = _SIGNATURE.get(op)
        if sig is None or len(sig) != len(args):
            raise ValueError(f"invalid command {command!r}")
        for t, a in zip(sig, args):
            if t == "s":
                if not isinstance(a, str) or not a:
                    raise ValueError("expected nonempty string")
            elif t == "d":
                if type(a) is not int:
                    raise ValueError("expected integer delta")
            elif type(a) is not int or a < 0 or (t == "p" and a >= len(self.peers)):
                raise ValueError("invalid peer or packet index")

        if op == "idle":
            return self
        if op == "expire":
            if self.holder is not None:
                return replace(self, holder=None)
            return None
        if op == "timeout":
            # Caller observed no reply. Server may already have applied the request.
            return replace(self, timed_out=True) if self.pending else None
        if op == "ack":
            return replace(self, pending=None, timed_out=False) if self.pending else None
        i = args[0]
        if op == "invoke":
            return replace(self, pending=i) if self.pending is None else None
        if op == "retry":
            if self.pending == i and self.timed_out:
                return replace(self, timed_out=False)
            return None
        if op in ("cut", "heal"):
            pair = tuple(args)
            if (pair in self.cuts) == (op == "heal"):
                return replace(self, cuts=tuple(sorted(set(self.cuts) ^ {pair})))
            return None
        if op in ("deliver", "drop", "duplicate"):
            if i >= len(self.packets):
                return None
            src, dst, _ = self.packets[i]
            if op == "duplicate":
                return replace(self, packets=self.packets + (self.packets[i],))
            if op == "deliver" and (
                (src, dst) in self.cuts or self.peers[dst].mode != "running"
            ):
                return None
            return replace(self, packets=self.packets[:i] + self.packets[i + 1:])

        peer = self.peers[i]

        def update(**changes):
            peers = self.peers[:i] + (replace(peer, **changes),) + self.peers[i + 1:]
            return replace(self, peers=peers)

        if op in ("join", "leave"):
            return update(member=op == "join") if peer.member != (op == "join") else None
        if op == "skew":
            return update(clock=peer.clock + args[1])
        if op == "corrupt":
            return update(disk=args[1])
        if op == "crash" and peer.mode != "down":
            return update(mode="down", cache="", token=0)
        if op == "restart" and peer.mode == "down":
            return update(mode="running", cache=peer.disk)
        if op == "upgrade" and peer.mode == "down":
            return update(version=peer.version + 1)
        if op == "resume" and peer.mode == "paused":
            return update(mode="running")
        if peer.mode != "running":
            return None
        if op == "pause":
            return update(mode="paused")
        if op == "send":
            return replace(self, packets=self.packets + (tuple(args),))
        if op == "write":
            return update(cache=args[1])
        if op == "sync":
            return update(disk=peer.cache)
        if op == "acquire" and self.holder is None and peer.member:
            lease = update(token=self.epoch + 1)
            return replace(lease, holder=i, epoch=self.epoch + 1)
        if op == "use" and peer.token:
            # Let the system under test decide whether to accept a stale token.
            return self
        if op == "move" and self.moving_to is None and peer.member and self.owner != i:
            return replace(self, moving_to=i)
        if op == "finish" and self.moving_to == i and peer.member:
            return replace(self, moving_to=None, owner=i)
        return None


_SIGNATURE = {
    **dict.fromkeys("idle expire timeout ack".split(), ""),
    **dict.fromkeys("invoke retry".split(), "s"),
    **dict.fromkeys("cut heal".split(), "pp"),
    **dict.fromkeys("deliver drop duplicate".split(), "i"),
    **dict.fromkeys("write corrupt".split(), "ps"),
    **dict.fromkeys(
        "join leave crash restart upgrade pause resume sync acquire use move finish".split(),
        "p",
    ),
    "send": "pps",
    "skew": "pd",
}


@dataclass(frozen=True)
class Snapshot:
    stage: int
    world: World
    app: object
    hazard: str | None = None


def campaign(count, stages, initial=None, transition=None, *, trap_assertions=False):
    """One enabled command per stage. The optional app reducer sees both worlds."""
    stages = tuple(tuple(tuple(cmd) for cmd in row) for row in stages)

    def successors(snapshot):
        if snapshot.hazard is not None or snapshot.stage == len(stages):
            return
        for command in stages[snapshot.stage]:
            after = snapshot.world.step(command)
            if after is None:
                continue
            app = snapshot.app
            hazard = None
            if transition is not None:
                try:
                    app = transition(app, snapshot.world, command, after)
                except AssertionError as error:
                    if not trap_assertions:
                        raise
                    hazard = str(error) or "AssertionError"
            yield json.dumps(command, separators=(",", ":")), Snapshot(
                snapshot.stage + 1, after, app, hazard
            )

    return Model([Snapshot(0, World.initial(count), initial)], successors)


def expand(count, prefix, choices):
    """Stateless JSON bridge. Foreign callers retain the app state and prefix."""
    world = World.initial(count)
    for command in prefix:
        world = world.step(command)
        if world is None:
            raise ValueError(f"disabled prefix command {command!r}")
    return {
        "world": asdict(world),
        "actions": [
            {"command": cmd, "world": asdict(target)}
            for cmd in choices
            if (target := world.step(cmd)) is not None
        ],
    }


if __name__ == "__main__":
    for line in sys.stdin:
        print(json.dumps(expand(**json.loads(line))), flush=True)
