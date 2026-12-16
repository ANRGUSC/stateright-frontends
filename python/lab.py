"""Run one protocol lesson or enumerate three-state graphs."""

import sys
import zlib
import stateright as sr


def majority(bits):
    return (bits & 7).bit_count() >= 2


def checksum(damaged):
    return zlib.crc32(b"commiu" if damaged else b"commit")


def run(lesson, backend, n, bug, mode):
    def safe(s):
        if lesson == "counter":
            return s <= 3
        if lesson == "mutex":
            return s != 3
        if lesson == "delivery":
            return s != 2
        if lesson == "election":
            return not (majority(s) and majority(s >> 3))
        if lesson == "commit":
            return ((s & 48) == 0 or (s & 192) == 0) and ((s & 48) == 0 or (s & 3) == 3)
        if lesson == "consensus":
            return not ((s & 64) != 0 and (s & 128) != 0)
        if lesson == "framing":
            return (s & 32) == 0
        if lesson == "repair":
            return s != 3
        if lesson == "graph":
            return s != 2
        if lesson == "stress":
            return s < n
        raise ValueError(lesson)

    def goal(s):
        if lesson == "counter":
            return s == 3
        if lesson == "mutex":
            return s == 2
        if lesson == "delivery":
            return s == 1
        if lesson == "election":
            return majority(s) or majority(s >> 3)
        if lesson == "commit":
            return (s & 48) == 48 or (s & 192) == 192
        if lesson == "consensus":
            return (s & 192) != 0
        if lesson == "framing":
            return (s & 16) != 0
        if lesson == "repair":
            return s == 2
        if lesson == "graph":
            return s == 2
        if lesson == "stress":
            return s == n - 1
        raise ValueError(lesson)

    def successors(s):
        transitions = []

        def emit(action, target):
            transitions.append((action, target))

        if lesson == "counter":
            # A fourth increment is an off-by-one fault.
            if s < 3 or (bug and s == 3):
                emit("+increment", s + 1)
        elif lesson == "mutex":
            # Bits 0 and 1 are the critical-section occupants.
            if s == 0 or (bug and s == 2):
                emit("enter A", s | 1)
            if s == 0 or (bug and s == 1):
                emit("+enter B", s | 2)
            if (s & 1) != 0:
                emit("+leave A", s ^ 1)
            if (s & 2) != 0:
                emit("leave B", s ^ 2)
        elif lesson == "delivery":
            # Lost packets leave the sender ready to retry.
            if s == 0:
                emit("drop", 0)
                emit("+deliver", 1)
                if bug:
                    emit("accept stale ack", 2)
        elif lesson == "election":
            # A and B have one vote bit per voter. A double vote can elect both.
            for i in range(3):
                if (s & (9 << i)) == 0 or bug:
                    if (s & (1 << i)) == 0:
                        emit("+vote A", s | (1 << i))
                    if (s & (8 << i)) == 0:
                        emit("+vote B", s | (8 << i))
        elif lesson == "commit":
            # Two-phase commit. Ready bits 1/2, durable decision 4/8.
            # Participants log commit at 16/32 or abort at 64/128.
            # The coordinator may crash once (256), then recover (512).
            if (s & 256) != 0:
                if bug and (s & 4) != 0:
                    emit("+forget decision", (s ^ 260) | 520)
                else:
                    emit("+recover log", (s ^ 256) | 512)
            else:
                if (s & 512) == 0:
                    emit("crash", s | 256)
                if (s & 12) == 0:
                    for i in range(2):
                        if (s & (1 << i)) == 0:
                            emit("+prepare", s | (1 << i))
                    if (s & 3) == 3:
                        emit("+log commit", s | 4)
                    emit("+log abort", s | 8)
                else:
                    for i in range(2):
                        if (s & (80 << i)) == 0:
                            emit("lose decision", s)
                            if (s & 4) != 0:
                                emit("+commit", s | (16 << i))
                            else:
                                emit("+abort", s | (64 << i))
        elif lesson == "consensus":
            # Single-decree consensus. Two ballots, three acceptors.
            # Ballot 1 proposes zero. Ballot 2 reads one of three quorums,
            # then proposes one only if that quorum saw no accepted zero.
            # Low 3 bits retain ballot 1 history. Bits 3..5 count ballot 2.
            # Bits 6/7 are learned values, 8/9 identify the new proposal.
            if (s & 768) == 0:
                for i in range(3):
                    if (s & (1 << i)) == 0:
                        emit("+accept zero", s | (1 << i))
                    if (s & (7 ^ (1 << i))) == 0 or bug:
                        emit("+prepare one", s | 512)
                    else:
                        emit("+inherit zero", s | 256)
            else:
                for i in range(3):
                    if (s & (8 << i)) == 0:
                        emit("+accept second", s | (8 << i))
            if majority(s) and (s & 64) == 0:
                emit("+learn first", s | 64)
            if majority(s >> 3) and (s & 192) != 192:
                if (s & 256) != 0 and (s & 64) == 0:
                    emit("+learn zero", s | 64)
                if (s & 512) != 0 and (s & 128) == 0:
                    emit("+learn one", s | 128)
        elif lesson == "framing":
            # Stop-and-wait over a lossy link with a real CRC32 implementation.
            # Frame in flight 1, damaged 2, received 4, ack in flight 8, done 16,
            # wrong bytes delivered 32, partition 64, healed 128.
            if (s & 16) == 0:
                if (s & 64) != 0:
                    emit("+heal link", (s ^ 64) | 128)
                else:
                    if (s & 128) == 0:
                        emit("partition", s | 64)
                    if (s & 8) != 0:
                        emit("drop ack", s ^ 8)
                        emit("+receive ack", (s ^ 8) | 16)
                    elif (s & 1) == 0:
                        emit("+send frame", s | 1)
                    else:
                        emit("lose frame", s & 252)
                        if (s & 2) == 0:
                            emit("flip bit", s | 2)
                        if bug or checksum((s & 2) != 0) == checksum(False):
                            if (s & 2) != 0:
                                emit("+deliver corrupt", (s & 252) | 44)
                            else:
                                emit("+deliver and ack", (s & 252) | 12)
                        else:
                            emit("+reject CRC", s & 252)
        elif lesson == "repair":
            # The receiver must acknowledge retries without applying a write twice.
            if s == 0:
                emit("+apply", 1)
            if s == 1:
                emit("+ack", 2)
                if bug:
                    emit("apply duplicate", 3)
                else:
                    emit("resend ack", 1)
        elif lesson == "graph":
            for i in range(3):
                if (n & (1 << (3 * s + i))) != 0:
                    if i == 2:
                        emit("+goal", i)
                    else:
                        emit("move", i)
        elif lesson == "stress":
            # A bounded binary tree avoids deep recursion in the host.
            for i in range(2):
                if 2 * s + i + 1 < n:
                    emit("branch", 2 * s + i + 1)
        return transitions

    model = sr.Model([0], successors)
    props = [sr.invariant("safe", safe)]
    if lesson != "stress":
        finish = sr.atom("goal", goal).eventually()
        work = sr.step("work", lambda s, a, t: a.startswith("+"))
        props.extend(
            [
                sr.reachable("possible", goal),
                sr.ltl("live", finish),
                sr.ltl("weak", finish, sr.weak(work)),
                sr.ltl("strong", finish, sr.strong(work)),
            ]
        )
    report = model.check(*props, backend=backend, mode=mode)
    if not report.complete:
        raise RuntimeError(report.results)
    for x in report.results:
        if x.trace:
            model.replay(x.trace, mode)
    print(
        n,
        mode,
        report.complete.states,
        report.complete.edges,
        report.complete.depth,
        *(x.name + "=" + x.verdict for x in report.results)
    )


def main(lesson="counter", backend="both", arg="0"):
    if lesson == "graph":
        for mask in range(int(arg) or 512):
            for mode in ("Terminal", "Tlc"):
                run(lesson, backend, mask, False, mode)
    else:
        run(lesson, backend, int(arg), arg == "1", "Terminal")


if __name__ == "__main__":
    main(*sys.argv[1:])
