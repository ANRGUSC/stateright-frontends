# Check real asyncio code

`stateright.aio` runs **your existing async functions** under every order in which their I/O and timers can complete. You do not write a model. It finds lost updates, deadlocks and crashes. It also finds what a test run cannot show, because no finite run can: a client that waits **forever**, or a retry loop that never succeeds.

```sh
python3 -m pip install ./python     # From a checkout. CPython 3.11 to 3.13.
python3 python/asyncio_demo.py
```

No checker executable is needed for the properties on this page unless stated.

## A lock that starves

Two clients poll until a lock is free. The code never deadlocks and each critical section is safe.

```python
import asyncio
import stateright as sr
from stateright import aio

async def scenario(w):
    lock = asyncio.Lock()

    async def client(name):
        while True:
            while lock.locked():
                await asyncio.sleep(0.1)
            async with lock:
                w.holder = name
                await aio.io("query")          # Stands in for the database.
            await aio.io("pause")

    async with asyncio.TaskGroup() as group:
        group.create_task(client("alice"))
        group.create_task(client("bob"))

def test_bob_is_served():
    holds = sr.atom("bob holds it", lambda w: w.holder == "bob")
    aio.verify(
        scenario,
        sr.ltl("bob is served again and again", holds.eventually().always()),
        setup=lambda: aio.World(holder=None),
    )
```

The test fails with an execution and the part of it that repeats forever. Every query, pause and timer in it completes, and Bob always wakes up at the wrong moment. Delete the polling loop and the same test passes, for **every** timing and any running time.

## Two bugs that shipped in CPython

`python3 python/asyncio_history.py` downloads `asyncio.Semaphore` from old releases and checks the original source.

| Release | Two looping clients | A waiter that times out |
|---|---|---|
| 3.10.2 | **Client 2 starves** in 9 states ([bpo-45997](https://bugs.python.org/issue45997)) | passes |
| 3.10.4 | passes | **Deadlock.** The semaphore stays taken ([gh-90155](https://github.com/python/cpython/issues/90155)) |
| 3.13 | passes | passes |

The fix for the first bug introduced the second one.

## Write a scenario

* A scenario is an async function of one argument, the *world*. Create locks, queues and tasks inside it. It runs many times, so it must not depend on anything left over from an earlier run.
* `setup` returns a fresh world. Store what the properties need as attributes. The default is an empty `aio.World()`.
* Replace external operations with `await aio.io("name", result=value)`. Use `await aio.choose("ok", "lost")` when the outcome varies. Pass them in where your code takes a client or a connection.
* Tasks, task groups, `gather`, `shield`, locks, semaphores, conditions, events, queues, `sleep`, timeouts and cancellation run unmodified. A function given to `asyncio.to_thread` runs atomically at the moment it completes.
* Real sockets, subprocesses and the `random` module are rejected.

| Call | Use |
|---|---|
| `aio.verify(scenario, *properties)` | In a test. Raises `aio.Failure` unless everything is established. |
| `aio.check(scenario, *properties)` | Returns a report. Print it or read `report["name"].verdict`. |
| `aio.replay(scenario, token)` | Run one reported execution under a debugger. |
| `aio.Program(scenario, *properties)` | Keep the graph. Use `model()` for a `stateright.Model` and `audit()` for a self-test. |

Deadlocks and exceptions that end the scenario are always checked. Properties come from the [usual vocabulary](guide.md), with predicates over the world.

| Question | Property |
|---|---|
| Is something always true? | `sr.invariant(name, p)` |
| Can it happen at all? | `sr.reachable(name, p)` |
| Is recovery always still possible? | `sr.always_reachable(name, p)` |
| Does it happen eventually, or again and again? | `sr.ltl(name, p.eventually())`, `sr.ltl(name, p.eventually().always())` |
| Is every request answered? | `sr.ltl(name, request.leads_to(answer))` |
| Any other LTL or CTL* formula | The same calls. These need a [checker executable](install.md) and use it automatically. |

## What is assumed

**Order.** Callbacks run in asyncio's own first-in, first-out order. The only choices are when each pending event completes and with which outcome. Completions are picked up between iterations of the loop, as in CPython.

**Progress.** Each pending event completes eventually, unless it is cancelled. This is assumed separately for each task and label. `aio.choose` makes no promise about outcomes. Use `fair=["ok"]` to say that repeating it forever cannot always avoid that outcome. These assumptions apply to LTL formulas. CTL* formulas have none.

**Time.** The loop's clock stands still and a timer may fire at any moment, whatever its duration. A one-second timeout can beat a one-millisecond sleep, as on a stalled machine. A failure that relies on such an order may be too pessimistic for you. Read the steps marked `timer`.

## Why endless programs finish

Two moments of an execution count as one state only if everything the program can see is the same. That includes task and queue contents, local variables, the values a suspended expression has already computed, and which references are shared. `while True` then leads back to a known state, and the graph is finite.

* A counter or log that grows forever prevents this. The search stops at `max_states` (50,000 by default) or `max_seconds` and reports **Inconclusive**. `verify` treats that as a failure. Failures found before the limit are still real.
* Leave out irrelevant data with `abstract={Metrics: lambda m: None}`. This is your claim that it cannot influence the program. A wrong claim can hide failures.
* An object that cannot be read raises `aio.Unsupported`.
* Module variables used by the scenario's functions are included. Attributes read through another module, such as `settings.flag`, are not. Do not change them during a scenario.

## Evidence and limits

The [tests](../python/test_aio.py) run on CPython 3.11, 3.12 and 3.13.

* 300 random programs with random completion orders produced the same sequence of events on CPython's own `BaseEventLoop`.
* Random walks of live programs matched the merged graph at every step. An exhaustive search without merging gave the same behavior on small programs.
* The built-in liveness search agreed with Stateright-TL on 3,600 queries over random graphs, and with both engines on random programs.

This is testing, not a proof of the tool. A **Verified** result covers the scenario you wrote, with its number of tasks and its stand-ins for I/O. It says nothing about other scenarios, uvloop, or code that runs in threads between awaits. The number of states grows quickly with the number of independent tasks. Expect hundreds to a few thousand states per second.
