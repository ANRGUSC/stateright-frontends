"""Unit tests for the journal reader; optional browser tests via Playwright."""
import json
import tempfile
import unittest
from pathlib import Path

from serve import read_events


class JournalTest(unittest.TestCase):
    def test_incremental_and_partial(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "run.jsonl"
            self.assertEqual(read_events(p, 0)["events"], [])
            first = {"format": "modelcheck-run/1", "stage": "explore"}
            second = {"format": "modelcheck-run/1", "stage": "complete"}
            a = (json.dumps(first) + "\n").encode()
            b = (json.dumps(second) + "\n").encode()
            p.write_bytes(a + b[:5])
            r = read_events(p, 0)
            self.assertEqual(r["events"], [first])
            self.assertEqual(r["offset"], len(a))
            p.write_bytes(a + b)
            self.assertEqual(read_events(p, len(a))["events"], [second])
            p.write_bytes(a)
            self.assertTrue(read_events(p, len(a+b))["reset"])

    def test_malformed(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "log.jsonl"
            p.write_bytes(b"not JSON\n")
            with self.assertRaises(ValueError):
                read_events(p, 0)


if __name__ == "__main__":
    unittest.main()
