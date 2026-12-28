"""Asyncio-friendly MIDI input listener.

The mido `open_input` callback fires on the rtmidi background thread. We bounce
each event into an asyncio.Queue via `call_soon_threadsafe` so the FastAPI
WebSocket layer can `await queue.get()` from the main event loop.

Event format pushed onto the queue:
    {
        "kind": "note_on" | "note_off" | "sustain" | "cc",
        "pitch": int,        # 0-127 (0 for non-note events)
        "velocity": int,     # 0-127
        "channel": int,      # 0-15
        "t_perf": float,     # time.perf_counter() at the moment of the callback
        # for cc events only:
        "controller": int,
        "value": int,
    }
"""
from __future__ import annotations

import asyncio
import time
from typing import Optional

import mido


class MidiInputListener:
    """
    Opens a single mido input port and forwards every message as a dict
    onto the supplied asyncio.Queue. Safe to start/stop/restart.

    Use `set_port(name)` to swap ports at runtime; if running, the listener
    closes the current port and re-opens.
    """

    def __init__(self, port_name: str | None = None, keep_raw: bool = False) -> None:
        """``keep_raw`` adds the message's own bytes to every event as ``raw``, and passes
        on the kinds that are otherwise left out (kind ``other``), for recording."""
        self._keep_raw = keep_raw
        self._port_name = port_name
        self._port: Optional[mido.ports.BaseInput] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._queue: Optional[asyncio.Queue] = None
        self._running = False
        self._last_error: str | None = None

    # ---- Public state ----

    @property
    def running(self) -> bool:
        return self._running

    @property
    def port_name(self) -> str | None:
        return self._port_name

    @property
    def last_error(self) -> str | None:
        return self._last_error

    # ---- Public API ----

    async def start(
        self,
        loop: asyncio.AbstractEventLoop,
        queue: asyncio.Queue,
        port_name: str | None = None,
    ) -> bool:
        """Open the MIDI input port and begin pushing events onto `queue`.

        Returns True on success, False if the port could not be opened (call
        `last_error` for the reason).
        """
        if port_name is not None:
            self._port_name = port_name
        self._loop = loop
        self._queue = queue

        if self._running:
            await self.stop()

        if not self._port_name:
            self._last_error = "No MIDI input port selected"
            return False

        try:
            # mido.open_input with `callback=` runs the callback on rtmidi's
            # own background thread - we never poll, the OS does it for us.
            self._port = mido.open_input(self._port_name, callback=self._on_message)
        except Exception as exc:
            self._last_error = f"Could not open {self._port_name}: {exc}"
            self._port = None
            return False

        self._running = True
        self._last_error = None
        return True

    async def stop(self) -> None:
        """Close the port cleanly. Safe to call multiple times."""
        self._running = False
        port = self._port
        self._port = None
        if port is not None:
            try:
                port.close()
            except Exception:
                pass

    async def set_port(
        self,
        port_name: str | None,
        loop: asyncio.AbstractEventLoop | None = None,
        queue: asyncio.Queue | None = None,
    ) -> bool:
        """Swap the active port. If the listener is running, restart on the
        new port; otherwise just remember the name for the next `start()`."""
        self._port_name = port_name
        if not self._running and port_name is None:
            return True
        if self._loop is None and loop is not None:
            self._loop = loop
        if self._queue is None and queue is not None:
            self._queue = queue
        if self._loop is None or self._queue is None:
            return False
        return await self.start(self._loop, self._queue, port_name=port_name)

    # ---- rtmidi callback (background thread) ----

    def _on_message(self, msg: mido.Message) -> None:
        """Called on rtmidi's worker thread. Marshal onto the asyncio loop."""
        loop = self._loop
        queue = self._queue
        if loop is None or queue is None or not self._running:
            return
        ev = self._to_event(msg)
        if self._keep_raw and not msg.is_realtime:
            ev = (ev or {"kind": "other", "t_perf": time.perf_counter()}) | {"raw": msg.bytes()}
        if ev is None:
            return
        # Schedule the put on the asyncio loop. put_nowait is fine since we
        # use an unbounded queue (no maxsize).
        try:
            loop.call_soon_threadsafe(queue.put_nowait, ev)
        except RuntimeError:
            # Loop has been closed during shutdown - drop the event.
            pass

    @staticmethod
    def _to_event(msg: mido.Message) -> dict | None:
        t = time.perf_counter()
        kind: str
        if msg.type == "note_on" and msg.velocity > 0:
            kind = "note_on"
            return {
                "kind": kind,
                "pitch": int(msg.note),
                "velocity": int(msg.velocity),
                "channel": int(msg.channel),
                "t_perf": t,
            }
        if msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
            return {
                "kind": "note_off",
                "pitch": int(msg.note),
                "velocity": int(msg.velocity),
                "channel": int(msg.channel),
                "t_perf": t,
            }
        if msg.type == "control_change":
            if msg.control == 64:
                # Sustain pedal: dedicated kind plus raw cc for completeness
                return {
                    "kind": "sustain",
                    "pitch": 0,
                    "velocity": int(msg.value),
                    "channel": int(msg.channel),
                    "controller": 64,
                    "value": int(msg.value),
                    "pressed": bool(msg.value >= 64),
                    "t_perf": t,
                }
            return {
                "kind": "cc",
                "pitch": 0,
                "velocity": 0,
                "channel": int(msg.channel),
                "controller": int(msg.control),
                "value": int(msg.value),
                "t_perf": t,
            }
        # Other message types (program_change, pitchwheel, etc.) are ignored
        # for now - the Nord doesn't use them in piano mode.
        return None
