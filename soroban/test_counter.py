import subprocess
import unittest

from counter import WORKER, check, counter
from frontend import model


class CounterTest(unittest.TestCase):
    def test_bound_and_distinct_histories(self):
        m = counter(1)
        start, = m.initial
        inc, reset = list(m.next(start))
        self.assertEqual((inc[1].value, reset[1].value), (1, 0))
        self.assertNotEqual(m.key(start), m.key(reset[1]))
        self.assertEqual(list(m.next(inc[1])), [])

    def test_unknown_action_fails(self):
        m = model(WORKER, ["bad"], 1)
        with self.assertRaises(subprocess.CalledProcessError):
            list(m.next(m.initial[0]))

    def test_check_and_replay(self):
        for backend in ("stateright", "stateright-tl"):
            with self.subTest(backend=backend):
                report = check(backend)
                self.assertEqual(report.complete.states, 15)
                self.assertEqual([r.verdict for r in report.results],
                                 ["Verified", "Witness", "Violated"])
                for result in report.results[1:]:
                    counter().replay(result.trace)


if __name__ == "__main__":
    unittest.main()
