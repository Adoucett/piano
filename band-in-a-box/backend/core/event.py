"""Domain types for note events captured during a session."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class NoteEvent:
    """A single completed (or in-progress) note in a session.

    t_on_ms / t_off_ms are offsets in milliseconds from the session's
    record-start moment. While the note is still being held, t_off_ms is
    None.
    """

    pitch: int
    velocity: int
    t_on_ms: float
    t_off_ms: float | None = None
    channel: int = 0

    @property
    def duration_ms(self) -> float:
        if self.t_off_ms is None:
            return 0.0
        return max(0.0, self.t_off_ms - self.t_on_ms)

    @property
    def is_complete(self) -> bool:
        return self.t_off_ms is not None


@dataclass
class SustainEvent:
    t_ms: float
    pressed: bool


@dataclass
class Session:
    """A recording session - just a container of NoteEvent + sustain pedal events."""

    notes: list[NoteEvent] = field(default_factory=list)
    sustain: list[SustainEvent] = field(default_factory=list)
    bpm: float = 92.0
    time_signature: tuple[int, int] = (4, 4)
    captured_freeform: bool = True
    started_at_perf: float = 0.0

    def total_duration_ms(self) -> float:
        if not self.notes:
            return 0.0
        end = max((n.t_off_ms or n.t_on_ms) for n in self.notes)
        return end
