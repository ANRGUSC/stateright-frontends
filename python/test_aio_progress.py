"""Fairness belongs to enabled edges and individually pending operations."""

import asyncio
import shutil
import sys
import unittest

if not (3, 11) <= sys.version_info < (3, 14):
    raise unittest.SkipTest("asyncio checker requires CPython 3.11 through 3.13")
import stateright as sr
from stateright import aio


class Progress(unittest.TestCase):
    def check_progress(self, run, expected):
        program = aio.Program(
            run,
            sr.ltl("progress", sr.atom("ok", lambda w: w.ok).eventually()),
            setup=lambda: aio.World(ok=False),
            merge=True,
            max_states=500,
        )
        self.assertTrue(program.complete)
        for backend in ["builtin"] + (
            ["stateright-tl"] if shutil.which("stateright-engine") else []
        ):
            with self.subTest(backend=backend):
                result = program.check(backend)["progress"]
                self.assertEqual(result.verdict, expected, result)

    def test_fairness_after_retry_cannot_force_exit(self):
        async def run(w):
            while await aio.choose("lost", "ok", label="send") == "lost":
                pass
            w.ok = True
            await aio.choose("lost", "ok", label="send", fair=["ok"])

        self.check_progress(run, "Violated")

    def test_duplicate_names_in_group(self):
        async def run(w):
            async def client(i):
                while True:
                    await aio.io("x")
                    if i:
                        w.ok = True

            async with asyncio.TaskGroup() as group:
                for i in range(2):
                    group.create_task(client(i), name="worker")

        self.check_progress(run, "Verified")

    def test_concurrent_workers_of_one_task(self):
        async def run(w):
            loop = asyncio.get_running_loop()
            first = loop.run_in_executor(None, setattr, w, "ok", True)
            while not first.done():
                await loop.run_in_executor(None, int, "1")

        self.check_progress(run, "Verified")
