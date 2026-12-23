import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest

from counter import WASM, WORKER, check, counter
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

    def test_invalid_wasm_is_never_replaced_by_native(self):
        with TemporaryDirectory() as tmp:
            malformed = Path(tmp) / "invalid.wasm"
            malformed.write_bytes(b"invalid")
            with self.assertRaises(subprocess.CalledProcessError):
                model(WORKER, ["inc"], 1, wasm=malformed)

    def test_native_wasm_parity_with_ledger(self):
        actions = ("@advance:1", "add_after:4:2", "reset")
        native, wasm = [model(WORKER, actions, 3, wasm=path) for path in (None, WASM)]
        queue = list(native.initial)
        self.assertEqual(queue, list(wasm.initial))
        observed = {}
        for state in queue:
            observed[state.calls] = state.value
            edges = list(native.next(state))
            self.assertEqual(edges, list(wasm.next(state)))
            queue.extend(target for _, target in edges)
        self.assertEqual(len(observed), 40)
        self.assertEqual(observed[("add_after:4:2", "@advance:1")], 0)
        self.assertEqual(observed[("@advance:1", "add_after:4:2")], 4)
        self.assertEqual(observed[("@advance:1", "add_after:4:2", "reset")], 0)

    def test_check_and_replay(self):
        for backend in ("stateright", "stateright-tl"):
            for path in (None, WASM):
                with self.subTest(backend=backend, wasm=path):
                    report = check(backend, wasm=path)
                    self.assertEqual(report.complete.states, 15)
                    self.assertEqual([r.verdict for r in report.results],
                                     ["Verified", "Witness", "Violated"])
                    for result in report.results[1:]:
                        counter(wasm=path).replay(result.trace, report.mode)


if __name__ == "__main__":
    unittest.main()
