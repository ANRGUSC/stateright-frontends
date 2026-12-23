import unittest

from benchmark import validate


class Coverage(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(suite="test", id=str(i), source=f"{i}.sol", generated=True,
                          executed=True, replayed=True, histories=3) for i in range(26)]
        self.inventory = {"test": [r["id"] for r in self.rows]}

    def test_complete(self):
        validate(self.rows, self.inventory)

    def test_missing_even_above_threshold(self):
        with self.assertRaises(ValueError):
            validate(self.rows[:-1], self.inventory)

    def test_default_coverage(self):
        rows = [dict(self.rows[0], suite="solidity", id=str(i), source=f"{i}.sol",
                     generatedWithoutHints=True, executedWithoutHints=True,
                     fundingHint=False, methodSelection=None) for i in range(27)]
        inventory = {"solidity": [r["id"] for r in rows]}
        validate(rows, inventory)
        rows[0]["fundingHint"] = True
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            validate(rows, inventory)
        rows[0]["executedWithoutHints"] = False
        with self.assertRaisesRegex(ValueError, "fewer than 27"):
            validate(rows, inventory)

    def test_duplicate_or_partial(self):
        for change in (dict(id="1"), dict(source="1.sol"), dict(histories=True),
                       dict(histories=1), dict(executed=False), dict(replayed="false")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate([{**self.rows[0], **change}, *self.rows[1:]], self.inventory)


if __name__ == "__main__":
    unittest.main()
