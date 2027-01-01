"""Backend matrix for Python tests.

The normal Rust-only jobs do not install experimental backends. The dedicated
Sanguine job explicitly requests those additional backends; missing engines in
that job fail the tests rather than being silently skipped.
"""
import os

import stateright as sr

TEST_BACKENDS = tuple(
    os.environ.get("SR_TEST_BACKENDS", "both,stateright,stateright-tl").split(",")
)
if not TEST_BACKENDS or any(b not in sr.ENGINES for b in TEST_BACKENDS):
    raise ValueError(f"unknown test backend in {TEST_BACKENDS!r}")
