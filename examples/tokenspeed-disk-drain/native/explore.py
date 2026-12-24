"""Schedule-prefix exploration through the actual pinned Rust Holder.

Every node is a new native execution; the finite tree avoids merging hidden
implementation state. Only the external gate-order grammar is handwritten.
"""
import argparse
from dataclasses import asdict, dataclass
import functools
import json
import os
from pathlib import Path
import subprocess
import sys

import stateright as sr

TEST = "peer::push::srtl_pilot::srtl_schedule"
CASES = ("read", "read_write")


def choices(case, prefix):
    """Only stop-initiated schedules; T is a retry after C."""
    if not prefix:
        return ("C", "V")
    actions = ("C", "V", "T", "R") + (("W",) if case == "read_write" else ())
    return tuple(a for a in actions if a not in prefix and (a != "T" or "C" in prefix))


def all_prefixes(case):
    todo = [()]
    while todo:
        prefix = todo.pop()
        yield prefix
        todo.extend(prefix + (a,) for a in choices(case, prefix))


@dataclass(frozen=True)
class Observation:
    registered: bool
    read_held: bool
    write_held: bool
    reply_attempts: int
    drops: int
    reply_while_write: int
    drop_while_read: int
    write_starts: int
    done: int
    acks: int
    unexpected: int
    ack_needed: int
    early_unpin: bool
    timed_out: bool


@dataclass(frozen=True)
class State:
    prefix: tuple
    observed: Observation


class Oracle:
    def __init__(self, binary, case, log):
        self.binary = binary
        self.case = case
        self.log = log
        self.calls = 0

    def execute(self, prefix):
        self.calls += 1
        env = dict(os.environ, SRTL_CASE=self.case, SRTL_PREFIX=",".join(prefix))
        run = subprocess.run([str(self.binary), TEST, "--ignored", "--exact", "--nocapture",
                              "--test-threads=1"], env=env, capture_output=True, text=True,
                             timeout=60)
        records = [line.split("SRTL_NATIVE ", 1)[1]
                   for line in run.stdout.splitlines() if "SRTL_NATIVE " in line]
        if run.returncode or len(records) != 1 or "1 passed" not in run.stdout:
            raise RuntimeError(f"Native oracle failed: {self.case} {prefix}\n{run.stdout}\n{run.stderr}")
        observed = Observation(**json.loads(records[0]))
        print(json.dumps({"case": self.case, "prefix": prefix,
                          "observed": asdict(observed)}, sort_keys=True), file=self.log, flush=True)
        return observed

    @functools.cache
    def state(self, prefix):
        return State(prefix, self.execute(prefix))


def query_list(case):
    read = sr.atom("callback held", lambda s: s.observed.read_held)
    write = sr.atom("write held", lambda s: s.observed.write_held)
    done = sr.atom("terminal reply observed", lambda s: s.observed.done == 1)
    registered = sr.atom("registered", lambda s: s.observed.registered)
    stopped = sr.atom("stop issued", lambda s: bool(s.prefix))
    control = sr.atom("cancel acknowledged", lambda s: s.observed.acks >= s.observed.ack_needed)
    props = [
        sr.invariant("native_registration_while_callback_held",
                     lambda s: not s.observed.read_held or s.observed.registered),
        sr.invariant("native_no_guard_drop_during_callback_hold",
                     lambda s: s.observed.drop_while_read == 0),
        sr.invariant("native_revoke_not_drained_while_callback_held",
                     lambda s: not s.observed.early_unpin),
        sr.invariant("native_no_reply_during_write_hold",
                     lambda s: s.observed.reply_while_write == 0 and
                               (not s.observed.write_held or s.observed.reply_attempts == 0)),
        sr.invariant("native_at_most_one_terminal",
                     lambda s: s.observed.reply_attempts <= 1 and s.observed.done <= 1),
        sr.invariant("native_at_most_one_drop", lambda s: s.observed.drops <= 1),
        sr.invariant("native_no_extra_mock_writes",
                     lambda s: s.observed.write_starts == int(case == "read_write")),
        sr.invariant("native_expected_reply_types", lambda s: s.observed.unexpected == 0),
        sr.invariant("native_bounded_progress_no_timeout", lambda s: not s.observed.timed_out),
        sr.invariant("native_ack_after_writes_retire", lambda s: not s.prefix or s.observed.write_held
                     or s.observed.acks >= s.observed.ack_needed),
        sr.invariant("native_drain_at_released_gates",
                     lambda s: not s.prefix or s.observed.read_held or s.observed.write_held
                     or not s.observed.registered),
        sr.invariant("native_reply_at_released_write",
                     lambda s: not s.prefix or s.observed.write_held or s.observed.done == 1),
        sr.ltl("all_schedules_eventually_drain_after_stop", stopped.leads_to(~registered)),
        sr.ltl("reply_after_write_gate_released", (stopped & ~write).leads_to(done)),
        sr.ltl("ack_after_write_gate_released", (stopped & ~write).leads_to(control)),
        sr.reachable("native_early_reply_during_callback_hold",
                     lambda s: s.observed.done == 1 and s.observed.read_held and s.observed.registered),
        sr.reachable("native_retry_ack_during_callback_hold",
                     lambda s: "T" in s.prefix and s.observed.acks >= 2 and s.observed.read_held),
    ]
    if case == "read_write":
        props += [sr.reachable("native_read_gate_released_while_write_held",
                               lambda s: "R" in s.prefix and not s.observed.read_held
                               and s.observed.write_held)]
    return props


def run_case(case, binary, log, backend):
    oracle = Oracle(binary, case, log)
    initial = oracle.state(())

    def next_states(s):
        for a in choices(case, s.prefix):
            yield a, oracle.state(s.prefix + (a,))

    model = sr.Model([initial], next_states)
    props = query_list(case)
    report = model.check(*props, backend=backend, mode="Terminal", timeout=1800,
                         limits={"states": 10000, "edges": 10000})
    prefixes = list(all_prefixes(case))
    if report.complete is None or report.complete.states != len(prefixes):
        raise RuntimeError(f"Incomplete native exploration {case}: {report.complete}")
    leaves = sum(not choices(case, p) for p in prefixes)
    # Terminal completion adds one synthetic stutter to each leaf.
    if report.complete.edges != len(prefixes) - 1 + leaves:
        raise RuntimeError(f"Unexpected tree edge count: {report.complete}")
    # Independently enumerate and confirm every grammar prefix was executed.
    if oracle.calls != len(prefixes):
        raise RuntimeError(f"Native executions {oracle.calls}, expected {len(prefixes)}")
    verdicts = {}
    for result in report.results:
        verdicts[result.name] = result.verdict
        if result.trace is not None:
            model.replay(result.trace, report.mode)
            # Independently rerun the actual endpoint of each returned trace,
            # rather than treating replay through the cached native states as
            # an independent execution.
            endpoint = (result.trace.prefix[-1].to if result.trace.prefix else result.trace.start)
            fresh = oracle.execute(endpoint.prefix)
            if fresh != endpoint.observed:
                raise RuntimeError(f"Unstable native observation on replay: {case} {endpoint.prefix}")
        expected = "Witness" if result.name in {
            "native_early_reply_during_callback_hold",
            "native_retry_ack_during_callback_hold",
            "native_read_gate_released_while_write_held",
        } else "Verified"
        if result.verdict != expected:
            # Keep the native observations and any model replay in the log.
            raise RuntimeError(f"{case}: {result.name}: {result.verdict}; expected {expected}")
    result = dict(case=case, states=report.complete.states, edges=report.complete.edges,
                  depth=report.complete.depth, complete_schedules=leaves,
                  native_prefix_executions=len(prefixes), fresh_replays=oracle.calls-len(prefixes),
                  verdicts=verdicts)
    print(json.dumps(result, sort_keys=True), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--backend", choices=("stateright-tl", "both"), default="both")
    parser.add_argument("--observations", type=Path, default=Path("native-observations.jsonl"))
    parser.add_argument("--summary", type=Path, default=Path("native-summary.json"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        for case in CASES:
            prefixes = list(all_prefixes(case))
            assert len(prefixes) == len(set(prefixes))
            print(case, len(prefixes), sum(not choices(case, p) for p in prefixes))
        return
    if args.binary is None:
        parser.error("--binary is required outside --dry-run")
    results = []
    with args.observations.open("w") as log:
        for case in CASES:
            results.append(run_case(case, args.binary.resolve(strict=True), log, args.backend))
    args.summary.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
