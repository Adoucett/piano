"""Virtual time: the real asyncio, without the waiting."""
import asyncio
import time

import pytest

from backend.engine.master_clock import MasterClock
from backend.engine.style_base import StyleEvent
from backend.engine.virtual_time import VirtualLoop, run_virtual


def test_timers_fire_in_order_and_on_time():
    async def main():
        loop, log = asyncio.get_running_loop(), []
        for s in (3, 1, 2.5, 0.001):
            loop.call_later(s, lambda s=s: log.append((s, loop.perf_counter())))
        await asyncio.sleep(4)
        return log

    log = run_virtual(main(), start=100.0)
    assert [s for s, _ in log] == [0.001, 1, 2.5, 3]
    assert all(abs(at - 100 - s) < 1e-4 for s, at in log)
    assert run_virtual(main(), start=100.0) == log


def test_an_hour_passes_in_a_moment():
    async def main():
        for _ in range(3600):
            await asyncio.sleep(1)
        return asyncio.get_running_loop().time()

    began = time.perf_counter()
    assert 3600 <= run_virtual(main()) < 3600.1
    assert time.perf_counter() - began < 1


def test_longer_than_asyncio_waits_at_once():
    async def main():
        await asyncio.sleep(3 * 86400)
        return asyncio.get_running_loop().time()

    assert run_virtual(main()) == pytest.approx(3 * 86400, abs=0.01)


def test_busy_wait_ends_and_perf_counter_stands_still():
    async def main():
        loop = asyncio.get_running_loop()
        target, looks = loop.time() + 0.0015, 0
        while loop.time() < target:
            looks += 1
        assert loop.perf_counter() == loop.perf_counter() >= target
        return looks

    assert 1400 < run_virtual(main()) < 1600


def test_cancelling_and_timeouts():
    async def main():
        loop, log = asyncio.get_running_loop(), []

        async def sleeper():
            try:
                await asyncio.sleep(1000)
            finally:
                log.append("cancelled")

        task = asyncio.create_task(sleeper())
        await asyncio.sleep(1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(asyncio.Event().wait(), 5)
        left = asyncio.create_task(sleeper())            # still going at the end: run_virtual ends it
        await asyncio.sleep(0)
        assert not left.done()
        return log, loop

    log, loop = run_virtual(main())
    assert log == ["cancelled", "cancelled"]
    assert loop.perf_counter() < 7 and loop.is_closed()


def test_deadlock_and_threads_are_errors():
    async def stuck():
        await asyncio.Event().wait()

    async def thread():
        await asyncio.to_thread(time.sleep, 0)

    with pytest.raises(RuntimeError, match="deadlock"):
        run_virtual(stuck())
    with pytest.raises(RuntimeError, match="threads"):
        run_virtual(thread())
    with pytest.raises(ValueError):
        VirtualLoop(1e12)


class Ticking:
    lookahead_beats = 1.0

    def bar_events(self, ctx):
        return [StyleEvent(t_offset_ms=int(b * 60_000 / ctx.bpm), channel_kind="bass", pitch=40 + b, velocity=80, duration_ms=200)
                for b in range(ctx.beats_per_bar)]


def test_the_real_clock_runs_the_same_twice():
    from backend.analysis.changes import parse_chord_symbol

    async def main():
        loop, log = asyncio.get_running_loop(), []

        def note(what):
            return lambda *a: log.append((loop.perf_counter(), what, *a))

        clock = MasterClock(on_piano_on=note("p"), on_piano_off=note("p-"), on_bass_on=note("b"), on_bass_off=note("b-"),
                            on_drum_on=note("d"), on_drum_off=note("d-"), styles={"ticking": Ticking()})
        await clock.start([parse_chord_symbol("C7")], bpm=120, style="ticking", count_in_bars=1, max_bars=100)
        await clock.wait()
        return log

    began = time.perf_counter()
    one = run_virtual(main())
    assert time.perf_counter() - began < 5
    assert one == run_virtual(main())
    ons = [e for e in one if e[1] == "b"]
    assert len(ons) == 400
    assert all(abs(e[0] - (2 + i / 2)) < 0.001 for i, e in enumerate(ons))
