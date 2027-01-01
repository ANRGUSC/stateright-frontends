import unittest
from dataclasses import replace

import stateright as sr
from test_backends import TEST_BACKENDS
from stateright.faults import World, campaign
from stateright.symmetry import Symmetry, canonical_world


def canonical(s):
    return tuple(sorted(s))


def writes(s):
    for i, value in enumerate(s):
        if not value:
            yield f"write {i}", s[:i] + (True,) + s[i + 1:]


class SymmetryTests(unittest.TestCase):
    def setUp(self):
        self.model = sr.Model([(False,) * 4], writes)
        self.q = Symmetry(self.model, canonical)
        self.prop = sr.reachable("all written", all)

    def test_differential_and_replay(self):
        progress = sr.atom("written", all).eventually()
        service = sr.weak(sr.step("any write", lambda s, a, t: a.startswith("write")))
        props = (
            self.prop,
            sr.ltl("fair progress", progress, service),
            sr.ltl("unconditional progress", progress),
            sr.always_reachable("can finish", all),
        )
        for mode in ("Terminal", "Tlc"):
            raw = self.model.check(*props, mode=mode)
            reduced = self.q.check(*props, mode=mode)
            self.assertEqual((raw.complete.states, reduced.complete.states), (16, 5))
            self.assertEqual(
                [r.verdict for r in reduced.results], [r.verdict for r in raw.results]
            )
            self.assertEqual(reduced.results[1].verdict, "Verified")
            self.assertEqual(len(reduced.results[0].trace.prefix), 4)
            for r in reduced.results:
                if r.trace:
                    self.q.replay(r.trace, mode)

    def test_hidden_labels_and_fairness(self):
        with self.assertRaisesRegex(ValueError, "state observations"):
            self.q.check(sr.reachable("zero written", lambda s: s[0]))
        zero = sr.step("write zero", lambda s, a, t: a == "write 0")
        with self.assertRaisesRegex(ValueError, "step observations"):
            self.q.check(sr.ltl("fair", sr.atom("all", all).eventually(), sr.weak(zero)))
        update = sr.step("updated", lambda s, a, t: t[int(a[-1])])
        with self.assertRaisesRegex(ValueError, "step observations"):
            self.q.check(sr.ltl("updated locally", update.always()))

    def test_fault_campaign(self):
        row = [("pause", i) for i in (1, 2, 3)]
        m = campaign(4, [row] * 3)
        q = Symmetry(m, lambda s: replace(s, world=canonical_world(s.world, (1, 2, 3))))
        prop = sr.reachable("paused", lambda s: all(p.mode == "paused" for p in s.world.peers[1:]))
        for backend in TEST_BACKENDS:
            full = m.check(prop, backend=backend)
            reduced = q.check(prop, backend=backend)
            self.assertEqual((full.complete.states, reduced.complete.states), (8, 4))
            self.assertEqual(reduced.results[0].verdict, "Witness")
            q.replay(reduced.results[0].trace)

    def test_world_references(self):
        def example(a, b):
            w = World.initial(3)
            for command in (
                ("move", a), ("finish", a), ("acquire", b), ("move", b),
                ("send", a, b, "A"), ("send", 0, a, "B"), ("cut", b, 0),
                ("write", a, "value"), ("sync", a), ("skew", b, -1),
            ):
                w = w.step(command)
            return w

        x, y = example(1, 2), example(2, 1)
        self.assertNotEqual(x, y)
        self.assertEqual(canonical_world(x, (1, 2)), canonical_world(y, (1, 2)))
        self.assertEqual(canonical_world(x, (0,)), x)
        for bad in ((-1,), (0, 0), (True,), (3,), range(7)):
            with self.assertRaises(ValueError):
                canonical_world(x, bad)

    def test_asymmetric_actions_and_limits(self):
        def select(s):
            return [(a, t) for a, t in writes(s) if a != "write 3"]

        with self.assertRaisesRegex(ValueError, "target classes"):
            Symmetry(sr.Model(self.model.initial, select), canonical).audit(self.prop)
        with self.assertRaisesRegex(ValueError, "state bound"):
            Symmetry(self.model, canonical, audit_states=5).check(self.prop)
        with self.assertRaisesRegex(ValueError, "edge bound"):
            Symmetry(self.model, canonical, audit_edges=1).check(self.prop)
        with self.assertRaisesRegex(ValueError, "idempotent"):
            Symmetry(self.model, lambda s: tuple(not b for b in s))
        q = Symmetry(self.model, canonical, assume_equivariant=True)
        self.assertEqual(q.check(self.prop, limits={"states": 5}).complete.states, 5)
        self.assertIsNone(q.check(self.prop, limits={"states": 4}).complete)
