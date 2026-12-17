"""Paired campaigns. Run with stateright-engine on PATH."""

import stateright as sr
from stateright.faults import campaign


def lease(fenced):
    def accept(highest, before, cmd, after):
        if cmd[0] != "use":
            return highest
        token = before.peers[cmd[1]].token
        if fenced and token < highest:
            return highest
        if token < highest:
            raise AssertionError("stale writer accepted")
        return token

    return campaign(2, [
        [("acquire", 0)],
        [("pause", 0)],
        [("expire",)],
        [("acquire", 1)],
        [("use", 1)],
        [("resume", 0)],
        [("use", 0)],
    ], 0, accept, trap_assertions=True)


def retry(deduplicate):
    def apply(applied, before, cmd, after):
        if cmd[0] == "deliver":
            request = before.packets[cmd[1]][2]
            if not deduplicate or request not in applied:
                return applied + (request,)
        return applied

    return campaign(2, [
        [("invoke", "inc-1")],
        [("send", 0, 1, "inc-1")],
        [("deliver", 0), ("drop", 0)],
        [("timeout",)],
        [("retry", "inc-1")],
        [("send", 0, 1, "inc-1")],
        [("deliver", 0)],
        [("ack",)],
    ], (), apply)


def persistence(sync_before_ack):
    return campaign(1, [
        [("invoke", "A")],
        [("write", 0, "A")],
        [("sync", 0)] if sync_before_ack else [("idle",)],
        [("ack",)],
        [("crash", 0)],
        [("restart", 0)],
    ])


CASES = (
    (lease, lambda s: s.hazard is None),
    (retry, lambda s: len(s.app) <= 1),
    (persistence, lambda s: s.stage < 6 or s.world.peers[0].cache == "A"),
)


if __name__ == "__main__":
    for example, safe in CASES:
        for hardened in (False, True):
            model = example(hardened)
            result = model.check(sr.invariant(example.__name__, safe)).results[0]
            print(result.name, "hardened" if hardened else "baseline", result.verdict)
            if result.trace:
                print("  ", " ".join(h.action for h in result.trace.prefix))
