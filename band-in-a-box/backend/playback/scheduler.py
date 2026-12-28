"""Minimal asyncio playback scheduler.

Replaces the old PyQt-QTimer-driven scheduler with a single asyncio Task.
Dispatches a list of timed `PlayEvent`s through a `MidiOutputRouter`.

This is the temporary scheduler used by Phase 3's "Play this standard"
button. Phase 4 will replace it with the full master clock that drives
drums + walking bass + piano comping in sync.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Iterable, Optional

from ..midi.output_router import MidiOutputRouter


@dataclass(frozen=True)
class PlayEvent:
    """A single timed MIDI event.

    Kept as a frozen dataclass for compatibility with the existing
    `backend.analysis.notation` module which builds `PlayEvent` lists from
    ChatMIDI packets.
    """
    t_ms: int
    kind: str           # "note_on" | "note_off" | "sustain"
    pitch: int = 0
    velocity: int = 0
    pressed: bool = False


def _order_key(ev: PlayEvent) -> tuple[int, int, int]:
    """Tie-break ordering for events at the same t_ms.

    Sustain-down comes BEFORE any same-time note_on (so the pedal captures
    the very first note). note_off at the same t as a new note_on plays
    AFTER the note_on, matching how a legato player feels.
    """
    if ev.kind == "sustain":
        return (0 if ev.pressed else 3, 0, 0)
    if ev.kind == "note_on":
        return (1, ev.pitch, ev.velocity)
    if ev.kind == "note_off":
        return (2, ev.pitch, 0)
    return (4, 0, 0)


class AsyncPlaybackScheduler:
    """asyncio-driven playback loop. Methods:

        scheduler = AsyncPlaybackScheduler(router)
        await scheduler.play(events, loop=False)
        await scheduler.stop()
    """

    def __init__(self, router: MidiOutputRouter) -> None:
        self._router = router
        self._task: Optional[asyncio.Task] = None
        self._held: set[int] = set()
        self._sustain_was_pressed = False
        self._stopping = asyncio.Event()

    @property
    def is_playing(self) -> bool:
        return self._task is not None and not self._task.done()

    async def play(
        self,
        events: Iterable[PlayEvent],
        loop: bool = False,
    ) -> None:
        """Begin playback. Cancels any in-flight playback first.

        Returns once the playback task has been scheduled - the actual
        dispatch runs in the background until events are exhausted (or
        forever if `loop=True`, until `stop()` is called).
        """
        await self.stop()
        evs = sorted(list(events), key=lambda e: (e.t_ms, _order_key(e)))
        if not evs:
            return
        self._stopping = asyncio.Event()
        self._task = asyncio.create_task(self._run(evs, loop))

    async def stop(self) -> None:
        """Stop playback, release held notes + sustain pedal, drop the task."""
        if self._task is not None and not self._task.done():
            self._stopping.set()
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
        self._task = None

        for p in list(self._held):
            try:
                self._router.note_off(p)
            except Exception:
                pass
        self._held.clear()
        if self._sustain_was_pressed:
            try:
                self._router.sustain(False)
            except Exception:
                pass
            self._sustain_was_pressed = False

    async def _run(self, events: list[PlayEvent], loop: bool) -> None:
        try:
            while True:
                t0 = time.perf_counter()
                for ev in events:
                    if self._stopping.is_set():
                        return
                    # Time to wait until this event's scheduled fire time.
                    target = t0 + ev.t_ms / 1000.0
                    delay = target - time.perf_counter()
                    if delay > 0:
                        try:
                            await asyncio.sleep(delay)
                        except asyncio.CancelledError:
                            return
                    self._dispatch(ev)
                if not loop:
                    return
        finally:
            # Always release notes/pedal when the task exits, even if the
            # caller didn't `await stop()`.
            for p in list(self._held):
                try:
                    self._router.note_off(p)
                except Exception:
                    pass
            self._held.clear()
            if self._sustain_was_pressed:
                try:
                    self._router.sustain(False)
                except Exception:
                    pass
                self._sustain_was_pressed = False

    def _dispatch(self, ev: PlayEvent) -> None:
        if ev.kind == "note_on":
            self._router.note_on(ev.pitch, ev.velocity)
            self._held.add(ev.pitch)
        elif ev.kind == "note_off":
            self._router.note_off(ev.pitch)
            self._held.discard(ev.pitch)
        elif ev.kind == "sustain":
            self._router.sustain(ev.pressed)
            self._sustain_was_pressed = ev.pressed
