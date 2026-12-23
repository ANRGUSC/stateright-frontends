"""Run after upstream.sh has built its Wasm examples."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from generate import WASM, check, generate, model, replay


class GenerateTest(unittest.TestCase):
    def test_metadata_and_replay(self):
        plan = generate(WASM.parent / "examples/pause.wasm")
        self.assertEqual(plan["outputs"], {"set": "void", "paused": "bool"})
        self.assertIn(["set", [{"bool": False}]], plan["actions"])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "pause.json"
            path.write_text(json.dumps(plan))
            self.assertEqual(check(path), 13)
            replay(path)
            trace = path.with_suffix(".trace.json")
            evidence = json.loads(trace.read_text())
            evidence["steps"][-1][2] = []
            trace.write_text(json.dumps(evidence))
            with self.assertRaisesRegex(ValueError, "wrong target"):
                replay(path)
        with self.assertRaisesRegex(ValueError, "Wasm changed"):
            model(dict(plan, sha256="bad"))

    def test_unsupported_signatures(self):
        plan = generate(WASM.parent / "examples/custom_types.wasm")
        self.assertIn("get_state", plan["skipped"])
        spec = [{"function_v0": {"name": "__constructor",
                                 "inputs": [{"type_": "address"}], "outputs": []}}]
        with patch("generate.worker", return_value=spec):
            with self.assertRaisesRegex(ValueError, "constructor"):
                generate(WASM)

    def test_invalid_module(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.wasm"
            path.write_bytes(b"bad")
            with self.assertRaisesRegex(RuntimeError, "SDK worker failed"):
                generate(path)


if __name__ == "__main__":
    unittest.main()
