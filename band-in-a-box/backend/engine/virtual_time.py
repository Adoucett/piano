"""An asyncio event loop whose clock is made up, so an hour of music runs in a moment.

Real asyncio code (``MasterClock``) runs on it unchanged, always with the same
result. Nothing sleeps: when there is nothing to do, the time jumps to the next timer.

Not supported: threads (``asyncio.to_thread``, ``run_in_executor``). Real work in
another thread takes no virtual time, so the result would depend on the machine.
"""
from __future__ import annotations

import asyncio
import selectors
from typing import Any, Coroutine, TypeVar

T = TypeVar("T")
TICK_S = 1e-6                    # every look at the clock takes this long


class _JumpingSelector:
    """The real selector, but waiting moves the virtual time instead of taking any."""

    def __init__(self, loop: VirtualLoop, real: selectors.BaseSelector) -> None:
        self._loop, self._real = loop, real

    def select(self, timeout: float | None = None) -> list:
        ready = self._real.select(0)
        if ready or (timeout is not None and timeout <= 0):
            return ready
        if timeout is None:
            raise RuntimeError("deadlock in virtual time: everything is waiting and no timer is set")
        self._loop._now += timeout
        return ready

    def __getattr__(self, name: str) -> Any:     # register, unregister, get_map, close ...
        return getattr(self._real, name)


class VirtualLoop(asyncio.SelectorEventLoop):
    def __init__(self, start: float = 0.0) -> None:
        self._now = float(start)
        super().__init__(selectors.DefaultSelector())
        if self._now + TICK_S <= self._now:
            self.close()
            raise ValueError(f"a start of {start} is too large to count microseconds from")
        self._selector = _JumpingSelector(self, self._selector)
        self._clock_resolution = 1e-9            # the same on every machine

    def time(self) -> float:
        """Virtual seconds. Creeps forward, so ``while loop.time() < target: pass`` ends."""
        self._now += TICK_S
        return self._now

    def perf_counter(self) -> float:
        """The same time, without moving it: stands in for ``time.perf_counter``."""
        return self._now

    def run_in_executor(self, executor: Any, func: Any, *args: Any) -> Any:
        raise RuntimeError("threads are not supported in virtual time")


def run_virtual(coro: Coroutine[Any, Any, T], start: float = 0.0) -> T:
    """``asyncio.run`` in virtual time: runs ``coro``, cancels what is left, closes the loop."""
    with asyncio.Runner(loop_factory=lambda: VirtualLoop(start)) as runner:
        return runner.run(coro)


__all__ = ["TICK_S", "VirtualLoop", "run_virtual"]
