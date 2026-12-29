"""History export and checker integration. Run from any working directory."""

import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "python"))
import histories
import stateright as sr

CHECKER = os.environ.get("SR_HISTORY") or shutil.which("stateright-history")
MAPPING = {
    "kind": "register",
    "initial": 0,
    "actions": {
        "put": {"invoke": 1, "op": "write", "value": 7},
        "ack": {"return": 1},
        "get": {"invoke": 2, "op": "read"},
        "stale": {"return": 2, "value": 0},
        "fresh": {"return": 2, "value": 7},
        "tick": None,
    },
}


def graph(*actions):
    rows = [
        dict(actions=[dict(name=a, to=i + 1, truth=[])], truth=[])
        for i, a in enumerate(actions)
    ]
    rows.append(dict(actions=[], truth=["done"]))
    return dict(
        format="scout/1", initial=[0], mode="Terminal", rows=rows, atoms={"done": "state"}
    )


def collect(data, mapping=MAPPING, depth=10, limit=100, checker=None):
    out = io.StringIO()
    counts = histories.run(data, mapping, depth, limit, out, checker)
    return counts, [json.loads(x) for x in out.getvalue().splitlines()]


class TestHistories(unittest.TestCase):
    def test_intervals_overlap_and_merge(self):
        g = graph("put", "get", "tick", "ack", "fresh")
        g["rows"][4]["actions"].append(dict(name="stale", to=5, truth=[]))
        stats, result = collect(g)
        self.assertEqual(stats["paths"], 2)
        self.assertEqual([h["operations"][1]["value"] for h in result], [7, 0])
        a, b = result[0]["operations"]
        self.assertEqual((a["start"], b["start"], a["end"], b["end"]), (0, 1, 3, 4))
        self.assertEqual(histories.status(stats), 0)
        stats, result = collect(g, limit=1)
        self.assertTrue(stats["path_cut"])
        self.assertEqual(histories.status(stats), 2)
        self.assertEqual(len(result), 1)

    def test_pending_drops_whole_path(self):
        stats, result = collect(graph("put", "get", "fresh"))
        self.assertFalse(result)
        self.assertEqual(stats["pending"], 1)
        self.assertEqual(histories.status(stats), 2)

    def test_cycle_and_empty_path(self):
        g = graph("put", "ack", "tick")
        g["rows"][3]["actions"].append(dict(name="tick", to=3))
        stats, result = collect(g, depth=25)
        self.assertEqual(len(result), 1)
        self.assertEqual(stats["depth_cut"], 1)
        self.assertEqual(histories.status(stats), 2)
        self.assertEqual(histories.status(collect(graph())[0]), 2)

    def test_bad_mapping_and_graph(self):
        for steps in [("ack",), ("put", "put"), ("typo",)]:
            with self.assertRaises(ValueError):
                collect(graph(*steps))
        g = graph("tick")
        g["rows"][0]["actions"][0]["to"] = -1
        with self.assertRaises(ValueError):
            collect(g)

    def test_multiple_roots_and_batching(self):
        g = graph("put", "ack")
        g["rows"][0]["actions"] *= 100
        g["initial"].append(2)
        stats, results = collect(g, limit=101)
        self.assertEqual(len(results), 100)
        self.assertEqual(stats["empty"], 1)
        self.assertFalse(stats["path_cut"])

    @unittest.skipUnless(CHECKER, "build stateright-history for integration tests")
    def test_real_checker(self):
        for steps, expected in [
            (("put", "ack", "get", "stale"), "Violated"),
            (("put", "get", "ack", "stale"), "Verified"),
        ]:
            counts, rows = collect(graph(*steps), checker=CHECKER)
            self.assertEqual(rows[0]["report"]["verdict"], expected)
            self.assertEqual(histories.status(counts), int(expected == "Violated"))
        mapping = dict(kind="transactions", actions={
            "abort": {"writes": {"x": 1}, "aborted": True},
            "read": {"reads": {"x": 1}},
        })
        _, rows = collect(graph("abort", "read"), mapping=mapping, checker=CHECKER)
        self.assertEqual(rows[0]["report"]["findings"][0]["kind"], "G1a")
        session = dict(MAPPING, kind="session")
        session["actions"] = dict(MAPPING["actions"], get={"invoke": 1, "op": "read"},
                                  stale={"return": 1, "value": 0})
        _, rows = collect(graph("put", "ack", "get", "stale"), session, checker=CHECKER)
        self.assertEqual(rows[0]["report"]["findings"][0]["kind"], "read-your-writes")

    @unittest.skipUnless(shutil.which("stateright-both"), "build both engines for recording")
    def test_real_recording(self):
        with tempfile.TemporaryDirectory() as tmp:
            for backend, key in [("both", "tl"), ("stateright-tl", "tl"), ("stateright", "upstream")]:
                path = Path(tmp) / f"{backend}.json"
                model = sr.Model([0], lambda i: [(["put", "ack"][i], i + 1)] if i < 2 else [])
                with patch.dict(os.environ, SR_RECORD=str(path)):
                    model.check(sr.reachable("done", lambda i: i == 2), backend=backend)
                record = json.loads(path.read_text())
                self.assertEqual(collect(record), collect(graph("put", "ack")))
                record[key].pop("complete")
                with self.assertRaises(ValueError):
                    collect(record)


if __name__ == "__main__":
    unittest.main()
