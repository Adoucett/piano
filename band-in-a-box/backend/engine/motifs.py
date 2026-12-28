"""A short memory of the pianist's rhythmic ideas, for bringing one back.

Each bar it is told where in the bar the pianist struck (quantised to eighths)
and roughly the shape of the line. When a figure it has heard before comes round
again - the same rhythm, a few bars later - :meth:`recall` offers it back, so the
band can lock in with an idea the pianist keeps returning to rather than only
with the last bar.

It only remembers; it plays nothing itself. The band decides what to do with a
recalled figure, and only when the experimental "remember my ideas" switch is on.
It has a :meth:`save`/restore so a bar written ahead and then taken back leaves no
false memory, exactly like the rest of :class:`~backend.engine.style_reactive.ReactiveBand`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

COOLDOWN = 4            # bars between one recalled figure and the next
MIN_ONSETS = 3          # a figure worth remembering has at least this many notes
KEEP = 24               # bars before a figure is forgotten
MIN_TIMES = 2           # heard at least this often before it is brought back
AWAY = 2                # ... and gone for at least this many bars, so its return means something


@dataclass(frozen=True)
class Motif:
    onsets: tuple[float, ...]    # eighth positions within a bar: 0, 0.5, 1.0, ...
    contour: tuple[int, ...]     # the line's steps in semitones, for a bass to lean on
    times: int                   # how often it has been heard
    away: int                    # bars since it was last heard


class MotifMemory:
    def __init__(self, cooldown: int = COOLDOWN, min_onsets: int = MIN_ONSETS, keep: int = KEEP) -> None:
        self._cooldown, self._min_onsets, self._keep = cooldown, min_onsets, keep
        self.reset()

    def reset(self) -> None:
        self._seen: dict[tuple[float, ...], list] = {}   # onsets -> [times, last_bar, contour]
        self._last_recall = -999

    def observe(self, bar_idx: int, onsets: tuple[float, ...], pitches: tuple[int, ...]) -> None:
        """Take in the figure the pianist just played in a bar."""
        onsets = tuple(sorted(set(onsets)))
        if len(onsets) < self._min_onsets:
            return
        contour = tuple(b - a for a, b in zip(pitches, pitches[1:]))[:6]
        row = self._seen.get(onsets)
        if row is None:
            self._seen[onsets] = [1, bar_idx, contour]
        else:
            row[0] += 1
            row[1] = bar_idx
            row[2] = contour or row[2]
        for k in [k for k, v in self._seen.items() if bar_idx - v[1] > self._keep]:
            del self._seen[k]

    def recall(self, bar_idx: int) -> Motif | None:
        """A figure heard before and gone for a while, ripe to bring back; else None."""
        if bar_idx - self._last_recall < self._cooldown:
            return None
        best = None
        for onsets, (times, last, contour) in self._seen.items():
            away = bar_idx - last
            if times >= MIN_TIMES and AWAY <= away <= self._keep:
                score = times - 0.1 * away
                if best is None or score > best[0]:
                    best = (score, onsets, times, away, contour)
        if best is None:
            return None
        self._last_recall = bar_idx
        _, onsets, times, away, contour = best
        return Motif(onsets, contour, times, away)

    def save(self) -> Callable[[], None]:
        """Capture the memory so a taken-back bar can put it back exactly."""
        seen = {k: list(v) for k, v in self._seen.items()}
        last = self._last_recall

        def restore() -> None:
            self._seen = {k: list(v) for k, v in seen.items()}
            self._last_recall = last

        return restore


__all__ = ["Motif", "MotifMemory"]
