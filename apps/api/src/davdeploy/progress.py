"""Show that a slow request is still running, in a terminal and to an agent.

The API does not report how far a request is, so the percentage is an estimate from elapsed time.
It always moves forward and stops at 99% until the answer arrives.
"""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TextIO

HALF_LIFE_SECONDS = 5.0
BAR_WIDTH = 24


def estimate(elapsed: float, half_life: float = HALF_LIFE_SECONDS) -> int:
    """50% after `half_life` seconds, then ever slower, never more than 99%."""
    elapsed = max(0.0, elapsed)
    return min(99, int(100 * elapsed / (elapsed + half_life)))


@contextmanager
def ticking(report: Callable[[int], None], interval: float) -> Iterator[None]:
    """Call `report` with the estimate every `interval` seconds until the block ends."""
    done = threading.Event()
    started = time.monotonic()

    def run() -> None:
        while not done.wait(interval):
            report(estimate(time.monotonic() - started))

    thread = threading.Thread(target=run, name="davdeploy-progress", daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        # Nothing may be written after this: the caller prints its result next.
        thread.join()


@contextmanager
def terminal_progress(label: str = "Working", stream: TextIO | None = None) -> Iterator[None]:
    """A moving bar on a terminal; a line every 10 seconds in a log or an agent's shell.

    It writes to stderr, so the JSON result on stdout stays clean.
    """
    out = stream or sys.stderr
    if not out.isatty():
        with ticking(lambda percent: print(f"davdeploy: {label}, about {percent}%", file=out, flush=True), 10):
            yield
        return

    def draw(percent: int) -> None:
        filled = BAR_WIDTH * percent // 100
        out.write(f"\r{label} [{'#' * filled}{'.' * (BAR_WIDTH - filled)}] {percent:3d}%")
        out.flush()

    shown = False

    def report(percent: int) -> None:
        nonlocal shown
        shown = True
        draw(percent)

    finished = False
    try:
        with ticking(report, 0.25):
            yield
        finished = True
    finally:
        if shown:
            if finished:
                draw(100)
            out.write("\n")
            out.flush()
