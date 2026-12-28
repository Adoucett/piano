"""A stand-in for the piano: replays a recorded take through the live input path."""
from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path
from typing import Callable, Sequence

import mido

from .input_listener import MidiInputListener

TICKS_PER_BEAT = 960

# (beat on, beat off, pitch, velocity), beat 0 = first bar of the chart
SimNote = tuple[float, float, int, int]


def load_take(path: str | Path, first_tick: int = 0) -> list[SimNote]:
    """Read ``[[tick on, tick off, pitch, velocity], ...]`` (960 ticks a beat)."""
    rows = json.loads(Path(path).read_text())
    return [((a - first_tick) / TICKS_PER_BEAT, (z - first_tick) / TICKS_PER_BEAT, p, v)
            for a, z, p, v, *_ in sorted(rows) if a >= first_tick]


class SimulatedPlayer(MidiInputListener):
    """Same interface as the real listener. A thread stands in for rtmidi's and
    calls the same callback, so queueing and timestamps are the real ones.

    ``grid`` returns ``(t_perf, beat, seconds per beat)`` once the clock is
    running (:attr:`PlayerWindow.grid`); the replay keeps to that tempo.
    """

    def __init__(self, notes: Sequence[SimNote], grid: Callable[[], tuple[float, float, float] | None]) -> None:
        super().__init__("simulated player")
        self._grid = grid
        self._quit = threading.Event()
        self._thread: threading.Thread | None = None
        # At the same instant, note-offs go first.
        self._script = sorted(
            [(on, 1, p, v) for on, _, p, v in notes] + [(off, 0, p, 0) for _, off, p, _ in notes]
        )

    async def start(self, loop: asyncio.AbstractEventLoop, queue: asyncio.Queue,
                    port_name: str | None = None) -> bool:
        self._loop, self._queue, self._running = loop, queue, True
        self._quit.clear()
        self._thread = threading.Thread(target=self._play, name="simulated-player", daemon=True)
        self._thread.start()
        return True

    async def stop(self) -> None:
        self._running = False
        self._quit.set()
        if self._thread is not None:
            await asyncio.to_thread(self._thread.join, 2.0)
            self._thread = None

    def _play(self) -> None:
        while (grid := self._grid()) is None:
            if self._quit.wait(0.005):
                return
        t0, beat0, spb = grid
        for beat, is_on, pitch, vel in self._script:
            delay = t0 + (beat - beat0) * spb - time.perf_counter()
            if delay > 0 and self._quit.wait(delay):
                return
            self._on_message(mido.Message("note_on" if is_on else "note_off", note=pitch, velocity=vel))
