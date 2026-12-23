from pathlib import Path
import shutil
import unittest

from move_model import _decode, machine


class OutputTests(unittest.TestCase):
    def test_unique_complete_result(self):
        queries = [("machine::initial()", range(2))]
        first = "[ PASS    ] 0x42::probe::sample_0_0\n"
        second = "[ FAIL    ] 0x42::probe::sample_0_1\n"
        self.assertEqual(_decode(second + first, queries), [0])
        for output in (first, first + first + second, first + second.replace("FAIL", "PASS"),
                       first.replace("PASS", "FAIL") + second):
            with self.assertRaises(ValueError):
                _decode(output, queries)


@unittest.skipUnless(shutil.which("aptos"), "requires Aptos CLI")
class MoveTests(unittest.TestCase):
    source = Path(__file__).with_name("counter.move")

    def test_full_graph(self):
        model = machine(self.source, 3, ["increment", "reset"])
        self.assertEqual(model.initial, (0,))
        self.assertEqual(model.next(0), (("increment", 1),))
        self.assertEqual(model.next(1), (("increment", 2), ("reset", 0)))
        self.assertEqual(model.next(2), (("reset", 0),))

    def test_missing_state_is_an_error(self):
        with self.assertRaisesRegex(RuntimeError, "no unique in-domain result"):
            machine(self.source, 2, ["increment", "reset"])


if __name__ == "__main__":
    unittest.main()
