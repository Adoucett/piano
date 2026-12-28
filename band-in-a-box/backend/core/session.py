"""Recording session - turns raw note_on/note_off events into NoteEvent objects.

Pure-Python state machine, no GUI framework. Callers (FastAPI handlers, future
async tasks) drive it directly via `on_note_on`/`on_note_off`/`on_sustain` and
read state via the `state`/`session` properties.
"""
from __future__ import annotations

import time
from enum import Enum, auto

from .event import NoteEvent, Session, SustainEvent


class RecState(Enum):
    IDLE = auto()
    ARMED = auto()
    RECORDING = auto()


class SessionRecorder:
    """
    Aggregates MIDI note_on/note_off events into a Session of NoteEvents.

    The recorder always tracks events for visualization, but the "session"
    buffer (the one that gets exported) is only populated while in the
    RECORDING state.
    """

    def __init__(self) -> None:
        self._state = RecState.IDLE
        self._session = Session()
        self._open_notes: dict[int, NoteEvent] = {}
        self._t0_perf: float = 0.0
        self._sustain_pressed = False

    @property
    def state(self) -> RecState:
        return self._state

    @property
    def session(self) -> Session:
        return self._session

    def set_bpm(self, bpm: float) -> None:
        self._session.bpm = float(bpm)

    def set_time_signature(self, num: int, den: int) -> None:
        self._session.time_signature = (int(num), int(den))

    def set_freeform(self, freeform: bool) -> None:
        self._session.captured_freeform = bool(freeform)

    def start_recording(self) -> None:
        if self._state == RecState.RECORDING:
            return
        self._session = Session(
            bpm=self._session.bpm,
            time_signature=self._session.time_signature,
            captured_freeform=self._session.captured_freeform,
        )
        self._open_notes.clear()
        self._t0_perf = time.perf_counter()
        self._session.started_at_perf = self._t0_perf
        self._state = RecState.RECORDING

    def stop(self) -> None:
        if self._state != RecState.RECORDING:
            self._state = RecState.IDLE
            return
        now_ms = (time.perf_counter() - self._t0_perf) * 1000.0
        for ev in list(self._open_notes.values()):
            if ev.t_off_ms is None:
                ev.t_off_ms = now_ms
        self._open_notes.clear()
        self._state = RecState.IDLE

    def clear(self) -> None:
        self._session = Session(
            bpm=self._session.bpm,
            time_signature=self._session.time_signature,
            captured_freeform=self._session.captured_freeform,
        )
        self._open_notes.clear()

    def on_note_on(self, pitch: int, velocity: int, t_perf: float) -> None:
        if self._state != RecState.RECORDING:
            return
        if pitch in self._open_notes:
            self._close(pitch, t_perf)
        t_ms = (t_perf - self._t0_perf) * 1000.0
        ev = NoteEvent(pitch=pitch, velocity=velocity, t_on_ms=t_ms)
        self._open_notes[pitch] = ev
        self._session.notes.append(ev)

    def on_note_off(self, pitch: int, velocity: int, t_perf: float) -> None:
        if self._state != RecState.RECORDING:
            return
        self._close(pitch, t_perf)

    def on_sustain(self, pressed: bool) -> None:
        if self._state != RecState.RECORDING:
            return
        t_ms = (time.perf_counter() - self._t0_perf) * 1000.0
        self._session.sustain.append(SustainEvent(t_ms=t_ms, pressed=pressed))
        self._sustain_pressed = pressed

    def _close(self, pitch: int, t_perf: float) -> None:
        ev = self._open_notes.pop(pitch, None)
        if ev is None:
            return
        ev.t_off_ms = (t_perf - self._t0_perf) * 1000.0
