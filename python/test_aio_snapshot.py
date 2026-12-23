"""Regressions for state merges that used to discard a failing branch."""

import asyncio
import collections
import contextvars
import io
import sys
import unittest
import weakref

if not (3, 11) <= sys.version_info < (3, 14):
    raise unittest.SkipTest("asyncio checker requires CPython 3.11 through 3.13")
from stateright import aio


class HiddenDeque(collections.deque):
    def __iter__(self):
        return iter(())


class HiddenInt(int):
    def __int__(self):
        return 0


class Referent:
    pass


class Snapshots(unittest.TestCase):
    def check_both_orders(self, scenario):
        # A collision can look correct if the failing branch is explored first.
        # Reverse the choices and require a replayable failure in both modes.
        for choices in ((1, 2), (2, 1)):
            for merge in (False, True):
                with self.subTest(choices=choices, merge=merge):

                    def setup(choices=choices):
                        return aio.World(choices=choices)

                    report = aio.check(scenario, setup=setup, merge=merge)
                    result = report[aio.CRASH]
                    self.assertEqual(result.verdict, "Violated", report)
                    with self.assertRaises(AssertionError):
                        aio.replay(scenario, result.token, setup=setup, merge=merge)

    def test_stream(self):
        async def run(w):
            f = io.StringIO(str(await aio.choose(*w.choices)))
            await asyncio.sleep(0)
            assert f.read() == "1"

        self.check_both_orders(run)

    def test_set_iteration(self):
        async def run(w):
            items = set((1, 9) if await aio.choose(*w.choices) == 1 else (9, 1))
            await asyncio.sleep(0)
            assert next(iter(items)) == 1

        self.check_both_orders(run)

    def test_timer_deadline(self):
        async def run(w):
            handle = asyncio.get_running_loop().call_later(
                await aio.choose(*w.choices), lambda: None
            )
            await asyncio.sleep(0)
            assert handle.when() == 1

        self.check_both_orders(run)

    def test_context_default(self):
        async def run(w):
            v = contextvars.ContextVar("v", default=await aio.choose(*w.choices))
            await asyncio.sleep(0)
            assert v.get() == 1

        self.check_both_orders(run)

    def test_class_attributes(self):
        async def run(w):
            class C:
                pass

            C.flag = await aio.choose(*w.choices)
            await asyncio.sleep(0)
            assert C.flag == 1

        self.check_both_orders(run)

    def test_class_function(self):
        async def run(w):
            class C:
                pass

            C.f = (lambda: 1) if await aio.choose(*w.choices) == 1 else (lambda: 2)
            await asyncio.sleep(0)
            assert C.f() == 1

        self.check_both_orders(run)

    def test_weak_target_alias(self):
        async def run(w):
            left, right = Referent(), Referent()
            ref = weakref.ref(left if await aio.choose(*w.choices) == 1 else right)
            await asyncio.sleep(0)
            right.changed = True
            assert not hasattr(ref(), "changed")

        self.check_both_orders(run)

    def test_deque_iteration_override(self):
        async def run(w):
            data = HiddenDeque([await aio.choose(*w.choices)])
            await asyncio.sleep(0)
            assert data[0] == 1

        self.check_both_orders(run)

    def test_int_conversion_override(self):
        async def run(w):
            data = HiddenInt(await aio.choose(*w.choices))
            await asyncio.sleep(0)
            assert data == 1

        self.check_both_orders(run)

    def test_newline_history(self):
        async def run(w):
            stream = io.StringIO(newline=None)
            if await aio.choose(*w.choices) == 1:
                stream.write("\n")
            else:
                stream.write("\r")
            await asyncio.sleep(0)
            assert stream.newlines == "\n"

        self.check_both_orders(run)

    def test_hidden_set_pop_cursor(self):
        async def run(w):
            items = {1, 2}
            if await aio.choose(False, True):
                items.add(items.pop())
            await asyncio.sleep(0)
            assert items.pop() == 1

        self.assertEqual(aio.check(run)[aio.CRASH].verdict, "Violated")
        with self.assertRaisesRegex(aio.Unsupported, "set.pop"):
            aio.check(run, merge=True)
        self.assertIsNone(sys.getprofile())

    def test_pop_predicate(self):
        import stateright as sr

        async def run(w):
            await asyncio.sleep(0)

        with self.assertRaisesRegex(aio.Unsupported, "set.pop"):
            aio.check(run, sr.invariant("pop", lambda w: {1}.pop() == 1), merge=True)
