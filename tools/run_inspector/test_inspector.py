"""Unit tests for the journal reader; optional browser tests via Playwright."""
import json
import tempfile
import unittest
from pathlib import Path

from serve import read_events
from run import import_solver_reports
from export import export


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

    def test_solver_report_and_export(self):
        with tempfile.TemporaryDirectory() as d:
            p, report = Path(d)/"run.jsonl", Path(d)/"solver.jsonl"
            # Diagnostics are synthetic test data, not actual solver results.
            a = {"policy":"wide graph","backend":"Manyan","status":"complete_bound","us":12}
            b = {"policy":"induction","backend":"Spock","status":"proved","us":34,"query_index":2}
            first = (json.dumps(a)+"\n").encode()
            second = (json.dumps(b)+"\n").encode()
            report.write_bytes(first + second[:10])
            offset = import_solver_reports(p, report)
            self.assertEqual(offset, len(first))
            report.write_bytes(first + second)
            import_solver_reports(p, report, offset)
            events = read_events(p,0)["events"]
            self.assertEqual([e["data"]["solver"] for e in events], ["Manyan","Spock"])
            self.assertNotIn("query_index", events[0]["data"])
            self.assertEqual(events[1]["data"]["query_index"],2)
            html = export(journal=p, fragment=True)
            self.assertIn("Manyan",html)
            self.assertNotIn("fetch(",html)
            self.assertNotIn("<html",html)

    def test_malformed(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "log.jsonl"
            p.write_bytes(b"not JSON\n")
            with self.assertRaises(ValueError):
                read_events(p, 0)


if __name__ == "__main__":
    unittest.main()
