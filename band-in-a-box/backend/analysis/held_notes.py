"""A small rolling set of currently-held MIDI pitches with velocities."""
from __future__ import annotations


class HeldNotes:
    """Tracks pitches that are currently pressed (sustain pedal not considered)."""

    def __init__(self) -> None:
        self._held: dict[int, int] = {}

    def press(self, pitch: int, velocity: int) -> None:
        self._held[pitch] = velocity

    def release(self, pitch: int) -> None:
        self._held.pop(pitch, None)

    def clear(self) -> None:
        self._held.clear()

    def pitches(self) -> list[int]:
        return sorted(self._held.keys())

    def items(self) -> list[tuple[int, int]]:
        return sorted(self._held.items())

    def __len__(self) -> int:
        return len(self._held)

    def __contains__(self, pitch: int) -> bool:
        return pitch in self._held
