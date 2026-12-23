import shutil
import unittest

from allocation import run
from ledger import _status


class ReceiptTest(unittest.TestCase):
    def test_only_expected_move_aborts(self):
        receipt = dict(sender="42", success=False, gas_used=38,
                       vm_status="Move abort in 0x42::allocation: 0x7")
        self.assertEqual(_status(receipt, "0x42", (66, "allocation"), (7,)), 7)
        for changed in [
            {"sender": "11"},
            {"vm_status": "Discarded: INVALID_AUTH_KEY"},
            {"vm_status": "Move abort in 0x42::allocation: 0x8"},
            {"vm_status": "Move abort in 0x42::other: 0x7"},
            {"vm_status": "Move abort in 0x99::allocation: 0x7"},
            {"vm_status": "Out of gas"},
        ]:
            with self.assertRaises(RuntimeError):
                _status(receipt | changed, "0x42", (66, "allocation"), (7,))


@unittest.skipUnless(shutil.which("aptos") and shutil.which("stateright-both"),
                     "requires Aptos CLI and both engines")
class LedgerTest(unittest.TestCase):
    def test_signed_calls_resource_rollback_and_replay(self):
        report = run()
        self.assertEqual(report.complete.states, 7)
        self.assertEqual([r.verdict for r in report.results],
                         ["Verified", "Witness", "Violated"])
        first, second = report.results[1].trace.prefix
        self.assertIsNone(first.to.abort)
        self.assertEqual(second.to.abort, 7)
        self.assertEqual(first.to.resources, second.to.resources)
        self.assertGreater(second.to.gas, 0)
        self.assertEqual(report.results[2].trace.prefix[0].action, "bob")
