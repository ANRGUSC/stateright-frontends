import re
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from conformance import RECIPES, confirm, discover, generate


class ConformanceTests(unittest.TestCase):
    def test_all_profiles(self):
        self.assertEqual(len(RECIPES), 8)
        for name in RECIPES:
            with self.subTest(module=name):
                with self.assertRaisesRegex(ValueError, "missing public functions"):
                    generate(dict(module=name, api=[]))
                # Exercise the source generator independently of compiled API checks.
                api = set(re.findall(r"c::(\w+)", RECIPES[name][2]((1, 2, 1))[0]))
                code, states = generate(dict(module=name, api=api))
                self.assertEqual(len(states), 15)
                self.assertEqual(code.count("fun sample_"), 15)
                self.assertEqual(states[()], 0)
                self.assertGreater(states[1, 2, 1], 0)

    def test_require_exact_pass_set(self):
        ok = "[ PASS ] 0x42::probe::sample_0\n"
        confirm(ok, 0, 1)
        for output, status in [(ok, 1), (ok + ok, 0), ("", 0), (ok.replace("_0", "_1"), 0)]:
            with self.assertRaises(RuntimeError):
                confirm(output, status, 1)

    def test_reject_unsupported_input(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "subject.move"
            path.write_text("// module basics::counter;\nmodule other::counter;")
            with self.assertRaisesRegex(ValueError, "one supported"):
                discover(path)
