import stateright as sr
from stateright import aio


async def step(w):
    w.n = 1
    await aio.io("send")
    w.n = 2


report = aio.check(step, sr.invariant("bounded", lambda w: w.n <= 2),
                   sr.reachable("finished", lambda w: w.n == 2),
                   backend="stateright-tl", setup=lambda: aio.World(n=0))
for result in report.results:
    print(result.name, result.verdict)
