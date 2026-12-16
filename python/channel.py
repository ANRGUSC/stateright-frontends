"""Send N packets, retrying after a backoff on loss."""

import sys
import stateright as sr


def channel(n):
    def next_states(i):
        if i < 0:
            yield "retry", -i - 1
        elif i < n:
            yield "loss", -i - 1
            yield "deliver", i + 1

    return sr.Model([0], next_states)


def properties(n):
    done = sr.atom("done", lambda i: i == n)
    send = sr.step("send", lambda s, a, t: a == "deliver")
    return [
        sr.invariant("safe", lambda i: abs(i) <= n),
        sr.reachable("backoff", lambda i: i < 0),
        sr.invariant("lossless", lambda i: i >= 0),
        sr.ltl("live", done.eventually()),
        sr.ltl("weak", done.eventually(), sr.weak(send)),
        sr.ltl("strong", done.eventually(), sr.strong(send)),
        sr.ltl("response", (~done).leads_to(done)),
        sr.ltl("stable", done.always().eventually()),
        sr.ltl("recurs", done.eventually().always()),
        sr.ltl("first", send.next()),
        sr.ltl("until", (~done).until(done)),
        sr.ltl(
            "operators",
            ((done | ~done).weak_until(done) & done.release(done | ~done))
            .implies(done | ~done)
            .always(),
        ),
        sr.always_reachable("recover", lambda i: i == n),
    ]


def run(backend="stateright-tl", mode="Terminal", count="1", limit="0"):
    n = int(count)
    m = channel(n)
    r = m.check(
        *properties(n), backend=backend, mode=mode, limits={"states": int(limit)}
    )
    g = r.complete
    print(r.backend, g.states if g else 0, g.edges if g else 0, g.depth if g else 0)
    for x in r.results:
        if x.trace:
            m.replay(x.trace, mode)
        print(x.name, x.verdict, x.reason)


if __name__ == "__main__":
    run(*sys.argv[1:])
