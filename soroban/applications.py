"""Compare four separately compiled contracts with small accounting oracles."""
import stateright as sr

from counter import WORKER, WASM
from frontend import model


def escrow(calls):
    # The first expiry splits the order history into two time intervals.
    expiry = calls.index("@advance:2") if "@advance:2" in calls else len(calls)
    early = calls[:expiry]
    if "deposit:8" not in early:
        return 12, 0, 0, 0
    if "accept" in early[early.index("deposit:8") + 1:]:
        return 4, 0, 8, 2
    if "reclaim" in calls[expiry:]:
        return 12, 0, 0, 3
    return 4, 8, 0, 1


def token(calls):
    # Derive remaining supply from transfers instead of storing both balances.
    direct = delegated = approved = 0
    for call in calls:
        remaining = 10 - direct - delegated
        if call == "approve:6" and remaining >= 6:
            approved = delegated + 6
        elif call == "spend:4" and delegated + 4 <= approved and remaining >= 4:
            delegated += 4
        elif call == "transfer:7" and remaining >= 7:
            direct += 7
    total = direct + delegated
    return 10 - total, total, approved - delegated, delegated


def auction(calls):
    # The highest offer at the first successful settlement wins.
    amount = winner = paid = 0
    for call in calls:
        if call == "settle":
            if winner:
                paid = amount
                break
        else:
            _, actor, offer = call.split(":")
            if int(offer) > amount:
                amount, winner = int(offer), int(actor)
    return 10 - (winner == 1) * amount, 10 - (winner == 2) * amount, paid, winner


def multisig(calls):
    approvals = set()
    executed = 0
    for call in calls:
        if call == "execute":
            if len(approvals) >= 2:
                executed = 1
                break
        elif call.startswith("approve:"):
            approvals.add(int(call[-1]))
        else:
            approvals.discard(int(call[-1]))
    return 15 - 9 * executed, 9 * executed, sum(2**v for v in approvals), executed


def fields(state):
    return tuple(state.value.to_bytes(4, "big"))


def check(oracle, actions, accounting, goal, false_claim):
    name = oracle.__name__
    module = WASM.parent / "examples" / (name + ".wasm")
    depth = 4
    m = model(WORKER, actions, depth, wasm=module, read="observe")
    report = m.check(
        sr.invariant("reference agreement", lambda s: fields(s) == oracle(s.calls)),
        sr.invariant("accounting", lambda s: accounting(*fields(s))),
        sr.reachable(goal[0], lambda s: goal[1](*fields(s))),
        sr.invariant(false_claim[0], lambda s: false_claim[1](*fields(s))),
        backend="both", timeout=300,
    )
    expected = sum(len(actions) ** i for i in range(depth + 1))
    if not report.complete or report.complete.states != expected:
        raise RuntimeError(f"{name}: expected {expected} histories, got {report.complete}")
    if [r.verdict for r in report.results] != ["Verified", "Verified", "Witness", "Violated"]:
        raise RuntimeError(f"{name}: unexpected results {report.results}")
    for result in report.results[2:]:
        if not result.trace or not result.trace.prefix:
            raise RuntimeError(f"{name}: missing replayable evidence for {result.name}")
        m.replay(result.trace, report.mode)
    print("APP soroban", name, report.complete.states, flush=True)


if __name__ == "__main__":
    check(
        escrow, ("deposit:8", "accept", "@advance:2", "reclaim"),
        lambda buyer, held, seller, phase: buyer + held + seller == 12 and not (held and seller),
        ("refund after timeout", lambda buyer, h, s, phase: phase == 3 and buyer == 12),
        ("seller never receives payment", lambda b, h, seller, p: seller == 0),
    )
    check(
        token, ("approve:6", "spend:4", "transfer:7"),
        lambda owner, recipient, allowance, spent: owner + recipient == 10 and spent <= recipient,
        ("renewed allowance funds second spend", lambda o, r, a, spent: spent == 8),
        ("allowance never exceeds funds", lambda owner, r, allowance, s: allowance <= owner),
    )
    check(
        auction, ("bid:1:4", "bid:2:6", "bid:1:8", "settle"),
        lambda a, b, paid, winner: max(a, b) == 10 and (not paid or a + b + paid == 20),
        ("second bidder paid seller", lambda a, b, paid, w: w == 2 and paid == 6),
        ("first bidder always wins settled sale", lambda a, b, paid, w: not paid or w == 1),
    )
    check(
        multisig, ("approve:0", "approve:1", "approve:2", "revoke:0", "execute"),
        lambda vault, paid, mask, n: vault + paid == 15 and n <= 1 and (not n or mask.bit_count() >= 2),
        ("payment without member zero", lambda v, p, mask, n: n == 1 and mask == 6),
        ("payment needs unanimous vote", lambda v, p, mask, n: not n or mask == 7),
    )
