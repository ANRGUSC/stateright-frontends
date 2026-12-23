"""Signed application histories checked by both engines on a local Aptos VM."""
from pathlib import Path
import unittest

import stateright as sr
from ledger import Call, ledger


class Applications(unittest.TestCase):
    def check_case(self, name, resource, setup, actions, depth, invariant, target, false_claim):
        with ledger(Path(__file__).with_name("applications"),
                    ("publisher", "alice", "bob"), [setup], actions,
                    [("publisher", name + "::" + resource)], depth) as model:
            report = model.check(
                sr.invariant(name + " accounting and outcomes", invariant),
                sr.reachable(*target),
                sr.invariant(*false_claim),
                backend="both", timeout=360,
            )
            self.assertEqual(report.complete.states,
                             sum(len(actions) ** i for i in range(depth + 1)))
            self.assertEqual([r.verdict for r in report.results],
                             ["Verified", "Witness", "Violated"])
            for result in report.results[1:]:
                self.assertIsNotNone(result.trace)
                model.replay(result.trace, report.mode)
            print("APP", "aptos", name, report.complete.states, flush=True)

    def test_escrow(self):
        def settled_once(s):
            order = s.resource(0)
            expected = {(): (8, 0, 0), ("release",): (0, 8, 0),
                        ("refund",): (0, 0, 8)}[s.history[:1]]
            return (tuple(int(order[k]) for k in ("locked", "paid", "returned")) == expected
                    and s.abort == (11 if len(s.history) > 1 else None))

        self.check_case(
            "escrow", "Order",
            Call("publisher", "escrow::open", ("address:@alice", "address:@bob", "u64:8")),
            {"release": Call("alice", "escrow::settle", ("bool:true",), (11,)),
             "refund": Call("bob", "escrow::settle", ("bool:false",), (11,))},
            2, settled_once,
            ("release survives cancellation", lambda s: s.history == ("release", "refund")
             and int(s.resource(0)["paid"]) == 8),
            ("seller never refunds", lambda s: int(s.resource(0)["returned"]) == 0),
        )

    def test_token(self):
        def conserved(s):
            book = s.resource(0)
            left, right, fees = (int(book[k]) for k in ("left", "right", "fees"))
            # Only an initial Alice transfer can fund a later Bob transfer.
            expected = {(): (8, 0, 0, None), ("send",): (3, 4, 1, None),
                        ("return",): (8, 0, 0, 22),
                        ("send", "send"): (3, 4, 1, 22),
                        ("send", "return"): (5, 1, 2, None),
                        ("return", "send"): (3, 4, 1, None),
                        ("return", "return"): (8, 0, 0, 22)}
            return left + right + fees == 8 and (left, right, fees, s.abort) == expected[s.history]

        self.check_case(
            "token", "Book",
            Call("publisher", "token::issue", ("address:@alice", "address:@bob", "u64:8")),
            {"send": Call("alice", "token::transfer", ("bool:true", "u64:4"), (22,)),
             "return": Call("bob", "token::transfer", ("bool:false", "u64:2"), (22,))},
            2, conserved,
            ("two fees collected", lambda s: int(s.resource(0)["fees"]) == 2),
            ("every transfer settles", lambda s: s.abort is None),
        )

    def test_auction(self):
        def consistent(s):
            lot = s.resource(0)
            left, right, bid, proceeds = (int(lot[k]) for k in ("left", "right", "bid", "proceeds"))
            price = max(({"alice": 4, "bob": 7, "close": 0}[a] for a in s.history), default=0)
            sold = bool(price and s.history[-1] == "close")
            return (left + right + bid + proceeds == 20 and lot["sold"] == sold
                    and (bid, proceeds) == ((0, price) if sold else (price, 0))
                    and lot["bob_leads"] == (price == 7)
                    and left == (6 if price == 4 else 10)
                    and right == (3 if price == 7 else 10))

        self.check_case(
            "auction", "Lot",
            Call("publisher", "auction::open", ("address:@alice", "address:@bob")),
            {"alice": Call("alice", "auction::offer", ("bool:false", "u64:4"), (31,)),
             "bob": Call("bob", "auction::offer", ("bool:true", "u64:7"), (31,)),
             "close": Call("publisher", "auction::close", (), (33,))},
            2, consistent,
            ("seller receives seven", lambda s: int(s.resource(0)["proceeds"]) == 7),
            ("first bidder stays ahead", lambda s: s.history[:1] != ("alice",)
             or not s.resource(0)["bob_leads"]),
        )

    def test_multisig(self):
        def quorum(s):
            treasury = s.resource(0)
            paid = int(treasury["paid"])
            duplicate = bool(s.history and s.history[-1] in s.history[:-1])
            return (int(treasury["balance"]) + paid == 10
                    and treasury["a"] == ("alice" in s.history)
                    and treasury["b"] == ("bob" in s.history)
                    and paid == (7 if len(set(s.history)) == 2 else 0)
                    and s.abort == (41 if duplicate else None))

        self.check_case(
            "multisig", "Treasury",
            Call("publisher", "multisig::propose", ("address:@alice", "address:@bob")),
            {"alice": Call("alice", "multisig::approve", ("bool:false",), (41,)),
             "bob": Call("bob", "multisig::approve", ("bool:true",), (41,))},
            3, quorum,
            ("paid once after a repeated vote", lambda s: s.abort == 41
             and int(s.resource(0)["paid"]) == 7),
            ("any two votes suffice", lambda s: len(s.history) < 2
             or int(s.resource(0)["paid"]) == 7),
        )


if __name__ == "__main__":
    unittest.main()
