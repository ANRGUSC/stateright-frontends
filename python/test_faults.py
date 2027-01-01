import json
from pathlib import Path
import subprocess
import sys
import unittest

import stateright as sr
from test_backends import TEST_BACKENDS
from stateright.faults import World, campaign, expand
from fault_examples import CASES, lease


class Faults(unittest.TestCase):
    def test_network(self):
        w = World.initial(2).step(("send", 0, 1, "A")).step(("send", 1, 0, "B"))
        blocked = w.step(("cut", 0, 1))
        self.assertIsNone(blocked.step(("deliver", 0)))
        self.assertEqual(blocked.step(("heal", 0, 1)), w)
        self.assertEqual(blocked.step(("deliver", 1)).packets, ((0, 1, "A"),))
        self.assertEqual(w.step(("duplicate", 0)).step(("drop", 2)), w)
        self.assertEqual(w.step(("drop", 0)), w.step(("deliver", 0)))
        self.assertIsNone(w.step(("pause", 0)).step(("deliver", 1)))
        self.assertIsNone(w.step(("crash", 1)).step(("deliver", 0)))

    def test_classic_storage_failures(self):
        w = World.initial(3).step(("write", 0, "A")).step(("sync", 0))
        reboot = w.step(("write", 0, "B")).step(("crash", 0)).step(("restart", 0))
        self.assertEqual(reboot, w)
        corrupt = reboot.step(("corrupt", 0, "X"))
        self.assertEqual(corrupt.peers[0].cache, "A")
        self.assertEqual(corrupt.peers[1:], w.peers[1:])
        self.assertEqual(corrupt.step(("crash", 0)).step(("restart", 0)).peers[0].cache, "X")

    def test_reconfiguration(self):
        w = World.initial(3).step(("move", 1)).step(("leave", 1))
        self.assertIsNone(w.step(("finish", 1)))
        during = w.step(("crash", 1)).step(("upgrade", 1)).step(("join", 1))
        self.assertIsNone(during.step(("finish", 1)))
        self.assertEqual(during.owner, 0)
        after = during.step(("restart", 1)).step(("finish", 1))
        self.assertEqual(after.owner, 1)
        self.assertIsNone(after.moving_to)
        self.assertEqual([p.version for p in after.peers], [1, 2, 1])

    def test_expiry_and_jump(self):
        w = World.initial(2).step(("acquire", 0)).step(("pause", 0))
        self.assertIsNone(w.step(("use", 0)))
        self.assertIsNone(w.step(("acquire", 1)))
        w = w.step(("skew", 0, -1)).step(("expire",)).step(("acquire", 1))
        self.assertEqual(w.peers[0].clock, -1)
        self.assertEqual(w.peers[0].token, 1)
        self.assertEqual(w.peers[1].token, 2)
        self.assertIsNotNone(w.step(("resume", 0)).step(("use", 0)))

    def test_same_request_only(self):
        w = World.initial(2).step(("invoke", "x"))
        self.assertIsNone(w.step(("retry", "x")))
        self.assertIsNone(w.step(("timeout",)).step(("retry", "y")))
        w = w.step(("timeout",)).step(("retry", "x")).step(("ack",))
        self.assertIsNone(w.step(("retry", "x")))

    def test_malformed_inputs_and_unexpected_errors(self):
        for cmd in ((), ("write", 1, "x"), ("deliver", -1), ("heal", 0),
                    ("crash", True), ("send", 0, 0, 1), ("unknown",)):
            with self.assertRaises(ValueError):
                World.initial(1).step(cmd)
        with self.assertRaises(ValueError):
            expand(1, [["restart", 0]], [])

        def fail(*args):
            raise ArithmeticError()

        m = campaign(1, [[("idle",)]], transition=fail, trap_assertions=True)
        with self.assertRaises(ArithmeticError):
            list(m.next(m.initial[0]))

    def test_language_neutral_expansion(self):
        request = json.dumps(dict(count=2, prefix=[["send", 0, 1, "A"]],
                                  choices=[["deliver", 1], ["drop", 0], ["deliver", 0]]))
        out = subprocess.run(
            [sys.executable, "-m", "stateright.faults"],
            cwd=Path(__file__).resolve().parent,
            input=(request + "\n") * 2, text=True, capture_output=True, check=True,
        )
        a, b = out.stdout.splitlines()
        self.assertEqual(a, b)
        parsed = json.loads(a)
        self.assertEqual(parsed["world"]["packets"], [[0, 1, "A"]])
        self.assertEqual([edge["command"] for edge in parsed["actions"]],
                         [["drop", 0], ["deliver", 0]])

    def test_paired_backends_and_replay(self):
        for backend in TEST_BACKENDS:
            for case, safe in CASES:
                for hardened in (True, False):
                    with self.subTest(case=case.__name__, hardened=hardened, backend=backend):
                        m = case(hardened)
                        query = sr.invariant("contract", safe)
                        result = m.check(query, backend=backend).results[0]
                        self.assertEqual(result.verdict, "Verified" if hardened else "Violated")
                        if result.trace:
                            m.replay(result.trace)
                            self.assertFalse(safe(result.trace.prefix[-1].to))

    def test_hazard_lasso(self):
        m = lease(False)
        safe = sr.atom("no assertion", lambda s: s.hazard is None)
        r = m.check(sr.ltl("safe", safe.always())).results[0]
        self.assertEqual(r.verdict, "Violated")
        self.assertEqual(r.trace.prefix[-1].to.hazard, "stale writer accepted")
        self.assertEqual(r.trace.cycle[0].slot, -1)
        m.replay(r.trace)
