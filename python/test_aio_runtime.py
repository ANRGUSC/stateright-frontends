"""Regression checks for exception observation and modeled scheduling."""

import asyncio
import sys
import unittest

if sys.implementation.name != "cpython" or not (3, 11) <= sys.version_info < (3, 14):
    raise unittest.SkipTest("asyncio checker requires CPython 3.11 through 3.13")

import stateright as sr
from stateright import aio


class FalseError(Exception):
    def __bool__(self):
        return False


async def broken_child():
    raise AssertionError("background")


class Runtime(unittest.TestCase):
    def test_false_exception_and_detached_assertion_replay(self):
        async def false(w):
            raise FalseError()

        async def detached(w):
            asyncio.create_task(broken_child())
            await asyncio.sleep(0)

        for scenario, error in ((false, FalseError), (detached, AssertionError)):
            for merge in (False, True):
                with self.subTest(scenario=scenario.__name__, merge=merge):
                    result = aio.check(scenario, merge=merge)[aio.CRASH]
                    self.assertEqual(result.verdict, "Violated")
                    with self.assertRaises(error):
                        aio.replay(scenario, result.token, merge=merge)

    def test_pending_child_exception(self):
        async def blocked(w):
            asyncio.create_task(broken_child())
            await asyncio.Event().wait()

        async def looping(w):
            asyncio.create_task(broken_child())
            while True:
                await asyncio.sleep(0)

        async def handled(w):
            while True:
                t = asyncio.create_task(broken_child())
                await asyncio.sleep(0)
                self_error = t.exception()
                assert isinstance(self_error, AssertionError)

        for merge in (False, True):
            report = aio.check(blocked, merge=merge)
            self.assertEqual(report[aio.DEADLOCK].verdict, "Violated")
            self.assertEqual(report[aio.CRASH].verdict, "Inconclusive")

        r = aio.check(looping, merge=True, max_states=100)
        self.assertTrue(r.complete)
        self.assertEqual(r[aio.CRASH].verdict, "Inconclusive")
        self.assertIn("unretrieved", r[aio.CRASH].reason)
        aio.verify(handled, merge=True, max_states=100)

    def test_loop_and_worker_context(self):
        async def run(w):
            loop = asyncio.get_running_loop()
            try:
                await asyncio.to_thread(asyncio.get_running_loop)
            except RuntimeError:
                assert asyncio.get_running_loop() is loop
                return
            raise AssertionError("a worker must not inherit the running loop")

        asyncio.run(run(None))
        for merge in (False, True):
            aio.verify(run, merge=merge)

    def test_native_types(self):
        async def run(w):
            assert type(asyncio.current_task()) is asyncio.Task
            assert type(asyncio.get_running_loop().create_future()) is asyncio.Future

        asyncio.run(run(None))
        aio.verify(run)

    def test_deadlines_and_replay(self):
        async def run(w):
            try:
                async with asyncio.timeout(1):
                    await asyncio.sleep(2)
            except TimeoutError:
                assert asyncio.get_running_loop().time() == 1
                raise ValueError("timeout at one")
            raise AssertionError("longer sleep won")

        r = aio.check(run, timer_order="deadline")
        self.assertEqual(r.timer_order, "deadline")
        self.assertEqual(r[aio.CRASH].verdict, "Violated")
        with self.assertRaisesRegex(ValueError, "timeout at one"):
            aio.replay(run, r[aio.CRASH].token, timer_order=r.timer_order)

        async def shorter(w):
            async with asyncio.timeout(2):
                await asyncio.sleep(1)

        aio.verify(shorter, timer_order="deadline")
        # The default intentionally explores a timeout beating a shorter sleep.
        self.assertEqual(aio.check(shorter)[aio.CRASH].verdict, "Violated")
        with self.assertRaises(ValueError):
            aio.check(shorter, merge=True, timer_order="deadline")
        with self.assertRaises(ValueError):
            aio.check(shorter, timer_order="typo")

    def test_deadline_ready_order_and_cancel(self):
        async def run(w):
            loop = asyncio.get_running_loop()
            log = []
            loop.call_soon(log.append, "ready")
            cancelled = loop.call_later(0, log.append, "cancelled")
            loop.call_soon(cancelled.cancel)
            loop.call_later(0, log.append, "due")
            loop.call_later(1, log.append, "one")
            await asyncio.sleep(2)
            assert log == ["ready", "due", "one"]
            assert loop.time() == 2

        aio.verify(run, timer_order="deadline")

    def test_tied_deadlines(self):
        async def run(w):
            loop = asyncio.get_running_loop()
            loop.call_at(1, w.log.append, "a")
            loop.call_at(1, w.log.append, "b")
            await asyncio.sleep(2)
            assert len(w.log) == 2

        aio.verify(
            run,
            sr.reachable("ab", lambda w: w.log == ["a", "b"]),
            sr.reachable("ba", lambda w: w.log == ["b", "a"]),
            setup=lambda: aio.World(log=[]),
            timer_order="deadline",
        )
