"""Offline, bounded lifecycle abstraction of TokenSpeed PR #5063.

This is not the production Rust implementation or a proof of it. See README.
"""
from dataclasses import dataclass, replace
import argparse
import json

import stateright as sr

TODO, READ, READ_OK, READ_FAIL, READY, WRITE, WRITE_OK, WRITE_FAIL, WRITE_UNKNOWN, DONE, DROP, ORPHAN = range(12)
READS = (READ, READ_OK, READ_FAIL)
WRITES = (WRITE, WRITE_OK, WRITE_FAIL, WRITE_UNKNOWN)


@dataclass(frozen=True)
class State:
    chunks: tuple[int, ...]
    stopped: bool = False
    running: bool = True
    revoke: bool = False
    unpinned: bool = False
    replies: int = 0
    reply_kind: str = "none"
    unknown: bool = False
    cancels: int = 0
    ack_latest: bool = False


def count(s, stages):
    return sum(p in stages for p in s.chunks)


def change(s, index, stage, **kwargs):
    parts = list(s.chunks)
    parts[index] = stage
    return replace(s, chunks=tuple(parts), **kwargs)


def respond(s, *, finish=False, duplicate=False):
    result = "unknown" if s.unknown else "failed" if s.stopped else "ok"
    if s.replies and not duplicate:
        return replace(s, running=not finish)
    return replace(s, running=not finish, replies=s.replies + 1,
                   reply_kind=result, ack_latest=s.cancels > 0)


def model(n, cap, variant):
    """One job/offer, n distinct chunks, cap total slots, write depth one."""
    def successors(s):
        # An explicit idle action permits indefinitely delayed I/O/scheduling.
        yield "idle", s
        if s.running and not s.stopped:
            yield "external_stop", replace(s, stopped=True)
        if not s.revoke and not s.unpinned:
            yield "offer_revoke", replace(s, revoke=True, stopped=True)
        if s.cancels < 2 and (s.running or s.stopped):
            # Coalesced acknowledgment obligation for the latest cancellation,
            # not a claim that every duplicated network datagram gets an ACK.
            yield "reader_cancel", replace(s, stopped=True, cancels=s.cancels + 1,
                                            ack_latest=s.replies > 0)
        if s.revoke and not s.running and not s.unpinned:
            yield "offer_release", replace(s, unpinned=True)
        for i, stage in enumerate(s.chunks):
            if stage == READ:
                yield f"read_callback_ok:{i}", change(s, i, READ_OK)
                yield f"read_callback_fail:{i}", change(s, i, READ_FAIL)
            elif stage == ORPHAN:
                yield f"read_callback_orphan:{i}", change(s, i, DROP)
            elif stage == WRITE:
                yield f"write_callback_ok:{i}", change(s, i, WRITE_OK)
                yield f"write_callback_fail:{i}", change(s, i, WRITE_FAIL)
                yield f"write_callback_unknown:{i}", change(s, i, WRITE_UNKNOWN)
        if not s.running:
            return
        reads, writes = count(s, READS), count(s, WRITES)
        if s.stopped:
            # The pre-fix abstraction removes tracking but does not magically
            # complete an outstanding physical read. Fixed keeps tracking.
            cleanup = tuple(
                DROP if stage == READY else
                (ORPHAN if stage == READ else DROP) if variant == "legacy" and stage in READS else
                stage for stage in s.chunks
            )
            if cleanup != s.chunks:
                yield "worker_cleanup", replace(s, chunks=cleanup)
                return
            if not writes and not reads:
                yield "worker_finish", respond(s, finish=True, duplicate=variant == "duplicate_reply")
                return
            if not writes and reads and not s.replies and variant != "late_reply":
                yield "worker_early_reply", respond(s)
                return
        elif not reads and not writes and all(p == DONE for p in s.chunks):
            yield "worker_finish", respond(s, finish=True)
            return
        if not s.stopped and TODO in s.chunks and reads + writes + count(s, (READY,)) < cap:
            yield "worker_submit_read", change(s, s.chunks.index(TODO), READ)
            return
        # Overapproximate dequeue order (the real completion channel is FIFO).
        for i, stage in enumerate(s.chunks):
            if stage == READ_OK:
                yield f"worker_read:{i}", change(s, i, DROP if s.stopped else READY)
            elif stage == READ_FAIL:
                yield f"worker_read_fail:{i}", change(s, i, DROP, stopped=True)
            elif stage == READY and not s.stopped and not writes:
                yield f"worker_submit_write:{i}", change(s, i, WRITE)
            elif stage in (WRITE_OK, WRITE_FAIL, WRITE_UNKNOWN):
                yield f"worker_write:{i}", change(s, i, DONE,
                    stopped=s.stopped or stage != WRITE_OK,
                    unknown=s.unknown or stage == WRITE_UNKNOWN)
    return sr.Model([State((TODO,) * n)], successors)


def queries(cap):
    stopped = sr.atom("stopped", lambda s: s.stopped)
    no_writes = sr.atom("writes retired", lambda s: count(s, WRITES) == 0)
    replied = sr.atom("replied", lambda s: s.replies > 0)
    pending_cancel = sr.atom("cancel pending", lambda s: s.cancels > 0 and not s.ack_latest)
    ack = sr.atom("latest cancel acknowledged", lambda s: s.ack_latest)
    drained = sr.atom("drained", lambda s: not s.running and not count(s, (READ, ORPHAN)))
    revoked = sr.atom("revoked", lambda s: s.revoke)
    unpinned = sr.atom("unpinned", lambda s: s.unpinned)
    worker = sr.weak(sr.step("worker", lambda s, a, t: a.startswith("worker_")))
    read = sr.weak(sr.step("read callback", lambda s, a, t: a.startswith("read_callback_")))
    write = sr.weak(sr.step("write callback", lambda s, a, t: a.startswith("write_callback_")))
    release = sr.weak(sr.step("offer release", lambda s, a, t: a == "offer_release"))
    # Finite work, each callback retires an outstanding operation or changes it
    # to a completed stage. No read fairness is needed for the early reply.
    common = [
        sr.invariant("physical_read_keeps_registration", lambda s: s.running or not count(s, (READ, ORPHAN))),
        sr.invariant("physical_read_keeps_pin", lambda s: not s.unpinned or not count(s, (READ, ORPHAN))),
        sr.invariant("reply_after_write_retirement", lambda s: not s.replies or not count(s, WRITES)),
        sr.invariant("terminal_reply_at_most_once", lambda s: s.replies <= 1),
        sr.invariant("slot_bound", lambda s: count(s, READS + WRITES + (READY,)) <= cap),
        sr.invariant("unknown_reply_not_success", lambda s: not (s.unknown and s.replies) or s.reply_kind == "unknown"),
        sr.reachable("early_reply_with_read_pending", lambda s: s.replies > 0 and s.running and count(s, (READ,)) > 0),
        sr.reachable("successful_push", lambda s: s.reply_kind == "ok"),
        sr.reachable("retry_ack_during_read_drain", lambda s: s.cancels == 2 and s.ack_latest and s.running and count(s, (READ,)) > 0),
        sr.reachable("stop_with_read_and_write_pending", lambda s: s.stopped and count(s, (READ,)) > 0 and count(s, (WRITE,)) > 0),
        sr.reachable("ready_while_write_pending", lambda s: count(s, (READY,)) > 0 and count(s, (WRITE,)) > 0),
        sr.ltl("reply_without_disk_fairness", (stopped & no_writes).leads_to(replied), worker),
        sr.ltl("cancel_ack_without_disk_fairness", (pending_cancel & no_writes).leads_to(ack), worker),
        sr.ltl("eventual_drain_with_io_fairness", stopped.leads_to(drained), worker, read, write),
        sr.ltl("eventual_release_with_io_fairness", revoked.leads_to(unpinned), worker, read, write, release),
        sr.ltl("unconditional_reply_negative_control", (stopped & no_writes).leads_to(replied)),
        sr.always_reachable("recovery_possible", lambda s: not s.running and not count(s, (READ, ORPHAN))),
    ]
    tl_only = [
        sr.ctlstar("reply_inevitable_from_stopped_no_writes",
                   ((stopped & no_writes).implies(replied.eventually().forall())).always().forall(), worker),
        sr.ltl("no_read_or_write_submission_after_stop",
               sr.step("no post-stop submit", lambda s, a, t: not s.stopped or not a.startswith("worker_submit_")).always()),
    ]
    return common, tl_only


def expected(name, variant, n, cap):
    if name == "unconditional_reply_negative_control":
        return "Violated"
    if name in ("physical_read_keeps_registration", "physical_read_keeps_pin") and variant == "legacy":
        return "Violated"
    if name == "terminal_reply_at_most_once" and variant == "duplicate_reply":
        return "Violated"
    if name in ("reply_without_disk_fairness", "cancel_ack_without_disk_fairness", "reply_inevitable_from_stopped_no_writes") and variant == "late_reply":
        return "Violated"
    if name in ("early_reply_with_read_pending", "retry_ack_during_read_drain"):
        return "Witness" if variant in ("fixed", "duplicate_reply") else "Unreachable"
    if name in ("stop_with_read_and_write_pending", "ready_while_write_pending"):
        return "Witness" if min(n, cap) >= 2 else "Unreachable"
    if name == "successful_push":
        return "Witness"
    return "Verified"


def run(n, cap, variant, backend, show_traces=False):
    m = model(n, cap, variant)
    common, tl_only = queries(cap)
    batches = [(backend, common), ("stateright-tl", tl_only)] if backend == "both" else [(backend, common + tl_only)]
    stats = None
    verdicts = {}
    replays = 0
    traces = {}
    for engine, properties in batches:
        report = m.check(*properties, backend=engine, mode="Terminal", timeout=120,
                         limits={"states": 200000, "edges": 2000000, "product_nodes": 3000000})
        assert report.complete is not None, (variant, n, cap, "incomplete graph")
        if stats is not None:
            assert stats == report.complete
        stats = report.complete
        for result in report.results:
            if result.trace:
                m.replay(result.trace, report.mode)
                replays += 1
                if show_traces:
                    traces[result.name] = {
                        "prefix": [hop.action for hop in result.trace.prefix],
                        "cycle": [hop.action for hop in result.trace.cycle],
                    }
            verdicts[result.name] = result.verdict
            assert result.verdict == expected(result.name, variant, n, cap), (variant, n, cap, result.name, result.verdict, result.reason)
    result = {"variant": variant, "chunks": n, "slots": cap, "backend": backend,
              "states": stats.states, "edges": stats.edges, "depth": stats.depth,
              "trace_replays": replays, "verdicts": verdicts}
    if show_traces:
        result["traces"] = traces
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("stateright-tl", "both"), default="stateright-tl")
    parser.add_argument("--full", action="store_true", help="include the larger 3-chunk configurations")
    parser.add_argument("--show-traces", action="store_true", help="include abstract replay actions")
    args = parser.parse_args()
    configs = [(1, 1), (2, 1), (2, 2)] + ([(3, 2), (3, 3)] if args.full else [])
    for n, cap in configs:
        for variant in ("legacy", "fixed", "late_reply", "duplicate_reply"):
            print(json.dumps(run(n, cap, variant, args.backend, args.show_traces), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
