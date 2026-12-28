"""The bass player: plans a line three bars ahead and plays one bar of it.

Every bar the line is planned again from the note just played, by a small beam
search. It weighs where each note sits in the chord, how it moves from the one
before, and how it leads into the next chord, and avoids bars it played lately.
Walking, broken time, two-feel and pedal are different ways to play that line.
"""
from __future__ import annotations

import math
import random
from collections import deque
from typing import TYPE_CHECKING, Sequence

from .harmony import Harmony, harmony_of

if TYPE_CHECKING:
    from .style_reactive import BarContext, Intent

LOW, HIGH = 28, 52               # E1 to E3, high end exclusive
KEEP = 36                        # lines followed at once while planning
PLAN_BARS = 3
# What it costs to move this many semitones; other leaps are not played.
MOVE = {0: 3.0, 1: 0.0, 2: 0.0, 3: 0.4, 4: 0.45, 5: 0.7, 7: 0.8, 12: 1.0}
STEPS = [(s * d, s, c) for s, c in MOVE.items() for d in ((1, -1) if s else (1,))]

# (beat, length, pitch, velocity on top of the bar's level)
Note = tuple[float, float, int, float]


class Bassist:
    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self._last = 40
        self._move = 0
        self._was: Harmony | None = None      # chord the last bar ended on
        self._used: deque[tuple] = deque(maxlen=24)
        self._pushed: int | None = None       # next downbeat, already played early
        self._last_push = -9

    # ----- the line -----------------------------------------------------------

    def _plan(self, bars: Sequence[tuple[Sequence, Sequence[int]]], bpb: int, centre: float,
              two: bool, home: bool, risk: float = 0.0) -> list[int]:
        beats: list[tuple[Harmony, bool, int]] = []      # chord, does it start here, beat of the bar
        for chords, splits in bars:
            at = 0
            for c, n in zip(chords, splits):
                h = harmony_of(c)
                for i in range(n):
                    beats.append((h, i == 0, at + i))
                at += n
        beats = beats[:max(bpb, (PLAN_BARS - 1) * bpb + 1)]    # up to the downbeat of the last bar
        rnd = self.rng.random
        whim, outside_cost = max(0.2, 0.9 + 0.8 * risk), 0.9 - 0.5 * risk    # how far it strays from the best line
        lines: dict[tuple[int, int], tuple[float, tuple[int, ...]]] = {(self._last, self._move): (0.0, ())}
        before = self._was
        for t, (h, starts, beat) in enumerate(beats):
            new_chord = starts and h != before
            note_cost: dict[int, float] = {}
            for p in range(LOW, HIGH):
                pc = p % 12
                if new_chord or (home and t == 0):
                    c = 0.0 if pc == h.bass else (6.0 if h.slash or pc not in h.tones else 2.6)
                elif beat == 0:                    # same chord again: an inversion is welcome
                    c = 0.0 if pc == h.bass else (1.0 if pc in h.tones else 6.0)
                elif beat == 2 and bpb == 4:
                    c = 0.1 if pc in h.tones else (0.9 if pc in h.scale else 5.0)
                    if two and pc == h.fifth:
                        c -= 0.4
                else:
                    c = 0.2 if pc in h.tones else (0.25 if pc in h.scale else outside_cost)
                note_cost[p] = c + 0.035 * abs(p - centre) + whim * rnd()
            grown: dict[tuple[int, int], tuple[float, tuple[int, ...]]] = {}
            for (q, move), (cost, path) in lines.items():
                outside = before is not None and q % 12 not in before.scale and q % 12 not in before.tones
                for step, size, move_cost in STEPS:
                    p = q + step
                    if not LOW <= p < HIGH:
                        continue
                    c = cost + note_cost[p] + move_cost
                    if outside and size != 1:      # a chromatic note has to resolve
                        c += 5.0
                    if new_chord:                  # how the line arrives at a chord
                        c += 0.0 if size == 1 else 0.25 if size == 2 else 0.3 if size in (5, 7) else 1.2
                    if move and step:
                        if (step > 0) != (move > 0):
                            c += 0.35 if abs(move) <= 2 else 0.0
                        elif abs(move) > 4 and size > 2:
                            c += 1.2
                    key = (p, max(-5, min(5, step)))
                    if key not in grown or c < grown[key][0]:
                        grown[key] = (c, path + (p,))
            if t == bpb - 1:
                chords = tuple(b[0] for b in beats[:bpb])
                grown = {k: (c + 1.5 * self._used.count((chords, path)), path) for k, (c, path) in grown.items()}
            lines = dict(sorted(grown.items(), key=lambda x: x[1][0])[:KEEP])
            before = h
        best = min(lines.values(), key=lambda x: x[0])[1][:bpb]
        self._used.append((tuple(b[0] for b in beats[:bpb]), best))
        return list(best)

    # ----- one bar --------------------------------------------------------------

    def play(self, ctx: "BarContext", it: "Intent") -> list[Note]:
        """Notes of the bar, or none if the chart wants no bass."""
        if it.bass == "none":
            self._pushed = None
            return []
        bpb, rng, first = ctx.beats_per_bar, self.rng, harmony_of(ctx.chords[0])
        following = harmony_of(ctx.next_chord) if ctx.next_chord else first
        if it.bass == "pedal":
            notes = self._pedal(it, first, bpb)
            self._pushed = None
        else:
            # Higher when the music is hot, a slow swell, and home to a low root at a section.
            centre = 35 + 10 * (it.heat - 0.4) + 3 * math.sin(2 * math.pi * it.since_start / 8)
            if it.section_start:
                centre = min(centre, 34)
            if it.low_hand > 0.5:                  # his left hand is down here: make room above
                centre += 3
            centre += it.register
            bars = [(ctx.chords, ctx.splits), *ctx.ahead]
            if len(bars) == 1 and ctx.next_chord:
                bars.append(([ctx.next_chord], [bpb]))
            line = self._plan(bars, bpb, centre, it.bass == "two", it.section_start, it.risk)
            tied = self._pushed is not None and self._pushed % 12 == first.bass
            if tied:
                line[0] = self._pushed
            notes = {"walk": self._walk, "broken": self._broken, "two": self._two}[it.bass](ctx, it, line, first)
            if tied:                               # that downbeat has sounded already
                notes = [n for n in notes if n[0] > 0.01]
            self._pushed = None
            self._last = line[-1]
            self._move = max(-5, min(5, line[-1] - line[-2])) if len(line) > 1 else 0
            notes = self._join(ctx, it, notes, line, following)
        self._was = harmony_of(ctx.chords[-1])
        return sorted(n for n in notes if n[0] < bpb)

    def _walk(self, ctx: "BarContext", it: "Intent", line: list[int], first: Harmony) -> list[Note]:
        lean = (1, 5, 1, 5) if ctx.beats_per_bar == 4 else (3, 1, 2)
        out: list[Note] = [(float(b), 0.9, p, lean[b % len(lean)]) for b, p in enumerate(line)]
        last = len(line) - 1
        lively = it.busy > 0.5 or it.phrase_end
        # On top of the quarters: at most one ornament a bar.
        if lively and last == 3 and self.rng.random() < 0.09:
            a = line[3]
            out[3] = (3.0, 0.3, a, 0)
            out += [(3 + 1 / 3, 0.28, line[2], -12), (3 + 2 / 3, 0.28, a, -7)]
        elif self.rng.random() < (0.08 + 0.3 * it.busy) * (1 + 0.8 * it.risk):
            b = self.rng.choice([i for i in range(last + 1) if i != 0] or [0])
            if b:                                  # a skipped ghost note leading into beat b
                pb, _, pp, pv = out[b - 1]
                out[b - 1] = (pb, 0.55, pp, pv)
                out.append((b - 0.5, 0.17, pp if self.rng.random() < 0.6 else line[b], -16))
        return out

    def _broken(self, ctx: "BarContext", it: "Intent", line: list[int], first: Harmony) -> list[Note]:
        if len(line) != 4:
            return self._two(ctx, it, line, first)
        if len(ctx.chords) > 1:                    # the second chord comes on beat 3
            return [(0.0, 1.4, line[0], 3), (1.5, 0.4, line[1], -5), (2.0, 0.9, line[2], 2), (3.0, 0.9, line[3], 3)]
        shape = self.rng.random()
        if shape < 0.5:
            return [(0.0, 1.4, line[0], 3), (1.5, 0.45, line[1], -4), (2.0, 0.9, line[2], 1), (3.0, 0.9, line[3], 3)]
        if shape < 0.8:
            return [(0.0, 0.9, line[0], 3), (1.0, 0.45, line[1], 1), (1.5, 1.4, line[2], 2), (3.0, 0.9, line[3], 3)]
        return [(0.0, 1.9, line[0], 3), (2.0, 1.4, line[2], 1), (3.5, 0.42, line[3], -4)]

    def _two(self, ctx: "BarContext", it: "Intent", line: list[int], first: Harmony) -> list[Note]:
        bpb = len(line)
        if bpb != 4:
            return [(0.0, bpb - 0.2, line[0], 3)] + ([(bpb - 1.0, 0.8, line[-1], -4)] if self.rng.random() < it.busy else [])
        out: list[Note] = [(0.0, 1.85, line[0], 3), (2.0, 1.85, line[2], 2)]
        r = self.rng.random()
        if r < 0.22 + 0.6 * it.busy:               # a pickup that leads into the next bar
            out[1] = (2.0, 1.4, line[2], 2)
            out.append((3.5, 0.42, line[3], -5))
        elif r < 0.34 + 0.8 * it.busy:
            out[1] = (2.0, 0.9, line[2], 2)
            out.append((3.0, 0.9, line[3], -1))
        if self.rng.random() < 0.35 * it.busy:     # and sometimes one into beat 3
            out[0] = (0.0, 1.35, line[0], 3)
            out.append((1.5, 0.3, line[1], -11))
        return out

    def _pedal(self, it: "Intent", h: Harmony, bpb: int) -> list[Note]:
        root = min((p for p in range(LOW, HIGH) if p % 12 == (h.bass if it.held is None else it.held)), key=lambda p: abs(p - 33))
        self._last, self._move = root, 0
        out: list[Note] = []
        half = bpb // 2 if bpb == 4 else bpb
        for b in range(0, bpb, half):
            if b and it.heat < 0.4 and self.rng.random() < 0.25:
                continue                           # let the downbeat ring
            if self.rng.random() < 0.25 + it.busy:
                out += [(float(b), half * 0.68, root, 3), (b + half - 0.5, 0.42, root, -6)]
            else:
                out.append((float(b), half - 0.15, root, 3))
        if bpb == 4 and (it.phrase_end or it.since_start % 2 == 1) and self.rng.random() < 0.7:
            below = [p for p in range(LOW, root) if p % 12 == h.fifth] if it.held is None or it.held == h.root else []
            other = max(below) if below and self.rng.random() < 0.6 else (root + 12 if root + 12 < HIGH else root)
            out = [n for n in out if n[0] < 3] + [(3.5, 0.42, other, -3)]
            out = [(b, min(n, 3.45 - b), p, v) for b, n, p, v in out if b < 3.4] + out[-1:]
        return out

    def _join(self, ctx: "BarContext", it: "Intent", notes: list[Note], line: list[int],
              following: Harmony) -> list[Note]:
        """Lock in with accents he keeps playing, and now and then push the next chord."""
        if ctx.beats_per_bar != 4:
            return notes
        if 1.5 in it.hits and self.rng.random() < 0.7:
            notes = self._put(notes, (1.5, 0.45, line[1], 5))
        asked = 3.5 in it.hits and self.rng.random() < 0.7
        rested = ctx.bar_idx - self._last_push >= 4
        if it.next_plays_bass and (asked or (rested and it.bass != "two" and self.rng.random() < 0.06 * (1 + 1.5 * max(-0.6, it.risk)))):
            p = min((p for p in range(LOW, HIGH) if p % 12 == following.bass), key=lambda p: abs(p - line[-1]) + 0.1 * abs(p - 36))
            notes = self._put(notes, (3.5, 1.4 if it.bass == "walk" else 1.9, p, 6))
            self._pushed, self._last_push = p, ctx.bar_idx
            self._last = p
        return notes

    @staticmethod
    def _put(notes: list[Note], new: Note) -> list[Note]:
        """Add a note, cutting short whatever would ring into it."""
        out = []
        for b, n, p, v in notes:
            if abs(b - new[0]) < 0.2:
                continue
            out.append((b, min(n, new[0] - b - 0.05) if b < new[0] < b + n else n, p, v))
        return out + [new]
