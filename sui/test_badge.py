from pathlib import Path
import unittest

from badge import check, observation
from objects import checked_model


class BadgeTest(unittest.TestCase):
    def test_transfer_and_replay(self):
        check()

    def test_wrong_owner_stops_exploration(self):
        def wrong(history):
            return 0 if history == ("send",) else observation(history)

        with self.assertRaisesRegex(RuntimeError, r"missing case IDs \[2\]"):
            checked_model(Path(__file__).with_name("badge.move"), ["award", "send"], 1, wrong)


if __name__ == "__main__":
    unittest.main()
