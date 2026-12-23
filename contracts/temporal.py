"""Progress templates for finite protocol graphs with explicit environment choices."""

import stateright as sr


def settlement(done, *fairness):
    """Eventually reach a terminal outcome, assuming the specified action fairness."""
    return sr.ltl("eventual settlement", sr.atom("settled", done).eventually(), *fairness)


def recovery(done):
    """From every reachable state at least one path leads to settlement (AG EF)."""
    return sr.always_reachable("settlement remains possible", done)


def recurring_redemption(opened, redeemed, *fairness):
    """A(GF open -> GF redeemed), on a cyclic model with repeatable requests."""
    request = sr.atom("opened", opened).eventually().always()
    receipt = sr.atom("redeemed", redeemed).eventually().always()
    return sr.ctlstar("recurring redemption", request.implies(receipt).forall(), *fairness)


def recoverable_progress(done, active):
    """One path stays active forever and can still settle at every point."""
    can_settle = sr.atom("settled", done).eventually().exists()
    running = sr.atom("active", active)
    return sr.ctlstar("indefinite activity with recovery", (running & can_settle).always().exists())


def workflow():
    """An escrow, a payment processor and a caller that can retry indefinitely."""
    return sr.Model(["funded"], {
        "funded": [("request", "pending")],
        "pending": [("retry", "pending"), ("pay", "paid")],
        "paid": [],
    }.__getitem__)


def demo():
    m = workflow()
    def done(s):
        return s == "paid"

    pay = sr.step("payout", lambda s, action, t: action == "pay")
    for backend in ("stateright", "stateright-tl"):
        for prop, expected in [
            (recovery(done), "Verified"),
            (settlement(done), "Violated"),
            (settlement(done, sr.weak(pay)), "Verified"),
        ]:
            report = m.check(prop, backend=backend)
            result, = report.results
            if not report.complete or result.verdict != expected:
                raise RuntimeError(result)
            if expected == "Violated":
                m.replay(result.trace, report.mode)
                if [h.action for h in result.trace.cycle] != ["retry"]:
                    raise RuntimeError("expected the retry cycle")
            print(backend, prop.name, "weak fairness" if prop.fair else "no fairness", result.verdict)

    prop = recoverable_progress(done, lambda s: not done(s))
    result, = m.check(prop).results
    if result.verdict != "Verified":
        raise RuntimeError(result)
    print("stateright-tl", prop.name, result.verdict)

    repeats = sr.Model(["open"], {
        "open": [("roll", "open"), ("redeem", "receipt")],
        "receipt": [("renew", "open")],
    }.__getitem__)
    redeem = sr.step("redeem", lambda s, a, t: a == "redeem")
    for fairness, expected in [((), "Violated"), ((sr.weak(redeem),), "Verified")]:
        prop = recurring_redemption(lambda s: s == "open", lambda s: s == "receipt", *fairness)
        result, = repeats.check(prop).results
        if result.verdict != expected:
            raise RuntimeError(result)
        print("stateright-tl", prop.name, "weak fairness" if fairness else "no fairness", result.verdict)


if __name__ == "__main__":
    demo()
