"""Check every declared prefix in Sui before querying the confirmed observations."""
from pathlib import Path
import stateright as sr
from objects import checked_model


def escrow(h):
    # Settlement consumes the deposit. Only prior delivery counts.
    prior = h[:h.index("settle")] if "settle" in h else h
    delivered = "confirm" in prior
    return 1000 * delivered + (5 if "settle" not in h else 500 if delivered else 50)


def token(h):
    sent = remaining = 0
    for action in h:
        if action == "approve":
            remaining = 3
        elif action == "owner" and sent <= 3:
            sent += 3
        elif action == "delegate" and remaining >= 2 and sent <= 4:
            sent += 2
            remaining -= 2
    return 6 - sent + 10 * sent + 100 * remaining


def auction(h):
    active = h[:h.index("close")] if "close" in h else h
    prices = [2 if x == "low" else 5 for x in active]
    high = max(prices, default=0)
    refund = 2 if high == 5 and prices[0] == 2 else 0
    closed = "close" in h
    return (high + 10 * (high + refund) + 100 * refund + 1000 * high * closed
            + 10000 * closed + 100000 * {0: 0, 2: 1, 5: 2}[high])


def multisig(h):
    signers = set()
    for a in h:
        if a != "execute":
            signers.add(a)
        elif len(signers) >= 2:
            return 100 * len(signers) + 45
    return 100 * len(signers) + 9


def balanced(v):
    return v % 10 + v // 10 % 10


def auction_balanced(v):
    proceeds, closed = v // 1000 % 10, v // 10000 % 10
    return (v // 10 % 10 == v // 100 % 10 + (proceeds if closed else v % 10)
            and proceeds == closed * (v % 10))


CASES = [
    (escrow, ("confirm", "settle", "seller_settle"), 3,
     lambda v: balanced(v) + v // 100 % 10 == 5 and (v // 100 % 10 == 0 or v >= 1000),
     1500, "seller receives funds", "no refund", lambda v: v // 10 % 10 == 0),
    (token, ("approve", "delegate", "owner"), 3,
     lambda v: balanced(v) == 6 and v // 100 <= 3,
     151, "owner and delegate both spend", "only multiples of three", lambda v: v % 10 % 3 == 0),
    (auction, ("low", "high", "close"), 3, auction_balanced,
     215275, "outbid refund and sale", "no refunds", lambda v: v // 100 % 10 == 0),
    (multisig, ("alice", "bob", "carol", "execute"), 4,
     lambda v: balanced(v) == 9 and (v % 100 == 9 or v // 100 >= 2),
     245, "two votes trigger payout on execution", "funds never leave", lambda v: v % 10 == 9),
]


def check(predict, labels, depth, invariant, goal, witness, control, false_claim):
    name = predict.__name__
    model = checked_model(Path(__file__).parent / "apps" / (name + ".move"),
                          labels, depth, predict)
    report = model.check(
        sr.invariant(name + " accounting", lambda s: invariant(s.value)),
        sr.reachable(witness, lambda s: s.value == goal),
        sr.invariant(control, lambda s: false_claim(s.value)),
        backend="both",
    )
    expected = sum(len(labels) ** i for i in range(depth + 1))
    if (not report.complete or report.complete.states != expected or
            [r.verdict for r in report.results] != ["Verified", "Witness", "Violated"]):
        raise RuntimeError(f"{name}: unexpected results {report.results}")
    for result in report.results[1:]:
        model.replay(result.trace, report.mode)
        print(result.name, result.verdict, [hop.action for hop in result.trace.prefix])
    print("APP sui", name, report.complete.states, flush=True)


if __name__ == "__main__":
    for case in CASES:
        check(*case)
