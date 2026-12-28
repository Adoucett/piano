"""The brush drummer: keeps time, comps in phrases, and marks the form.

Every stroke belongs to a layer (``time``, ``kick``, ``comp``, ``fill``,
``crash``, ``swirl``), so the band can still soften or drop a layer after the bar
has been written. A comping idea is kept for a few bars and varied, the way a
drummer develops one, instead of being drawn afresh every bar.
"""
from __future__ import annotations

import random
from typing import TYPE_CHECKING, NamedTuple, Sequence

if TYPE_CHECKING:
    from .style_reactive import BarContext, Intent

# Logic brush-kit keys; must stay equal to the constants in band.py (tested).
KIT = dict(kick=36, left=38, right=86, hat=33, ride=51, crash=49)
KICK, LEFT, RIGHT, HAT, RIDE, CRASH = (KIT[k] for k in ("kick", "left", "right", "hat", "ride", "crash"))
CRASH_2, TOM_LOW, TOM_MID, TOM_HIGH = 57, 41, 45, 48
RIDE_BELL, RIDE_INNER = 53, 59
# Long brush strokes, on an instrument of their own: (two outward, two back).
SWIRL = ((108, 109), (110, 111))

T = 1 / 3
# Fills as (beats before the barline, key), shortest first. Thirds are triplets.
FILLS: dict[float, tuple[tuple[tuple[float, int], ...], ...]] = {
    1.0: (((1, RIGHT), (.5, LEFT)),
          ((1, RIGHT), (2 * T, LEFT), (T, LEFT)),
          ((1, LEFT), (.5, TOM_LOW))),
    1.5: (((1.5, LEFT), (1, RIGHT), (.5, TOM_LOW)),
          ((1.5, RIGHT), (1, LEFT), (2 * T, TOM_HIGH), (T, TOM_LOW)),
          ((1.5, LEFT), (.5, RIGHT))),
    2.5: (((2.5, LEFT), (2, RIGHT), (1.5, LEFT), (1, RIGHT), (.5, LEFT)),
          ((2.5, RIGHT), (2, TOM_HIGH), (1.5, LEFT), (1, RIGHT), (.5, TOM_LOW)),
          ((2.5, LEFT), (1.5, TOM_HIGH), (1, LEFT), (2 * T, TOM_MID), (T, TOM_LOW)),
          ((2, RIGHT), (2 - T, LEFT), (2 - 2 * T, TOM_HIGH), (1, RIGHT), (2 * T, TOM_MID), (T, TOM_LOW))),
}
# Comping ideas over two bars, in beats.
CELLS = ((1.5, 5.5), (3.5, 6.5), (1.5, 3.5, 6), (2.5, 5.5, 7.5), (.5, 3.5), (7.5,), (1.5, 4.5, 7.5), (2.5, 3.5, 6.5))
# Kick patterns for the driving "train" feel.
TRAIN_KICKS = ((0,), (0, 2.5), (0, 1.5), (0, 2, 3.5), (0, 1.5, 2.5), (0, 1.5, 3))


class Stroke(NamedTuple):
    beat: float
    key: int
    velocity: float
    layer: str


class Drummer:
    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self._cell: tuple[float, ...] = ()
        self._cell_left = 0
        self._cell_bar = 0
        self._kicks: tuple[float, ...] = (0,)
        self._skips: tuple[float, ...] = (1.5, 3.5)
        self._motif: list[float] = []
        self.landing: float | None = None     # velocity of the last fill stroke, for the next downbeat

    def play(self, ctx: "BarContext", it: "Intent") -> list[Stroke]:
        if it.drums == "none":
            self.landing = None
            return []
        bpb, heat, rng = ctx.beats_per_bar, it.heat, self.rng
        hits: dict[tuple[float, int], Stroke] = {}

        def put(beat: float, key: int, vel: float, layer: str) -> None:
            if 0 <= beat < bpb - 0.01 and vel > hits.get((beat, key), Stroke(0, 0, 0, "")).velocity:
                hits[beat, key] = Stroke(beat, key, vel, layer)    # two reasons for one stroke: the louder wins

        back = (1, 3) if bpb == 4 else tuple(range(1, bpb))
        for q in back:
            put(q, HAT, 39 + 32 * heat, "time")
        if it.drums == "ride":
            self._ride(ctx, it, back, put)
        elif it.drums == "brushes":
            (self._train if it.driving else self._jazz)(ctx, it, back, put)
        if it.drums != "hats":
            self._comp(ctx, it, put)
        self._downbeat(ctx, it, put)
        for q in it.hits:                            # lock in with accents he keeps repeating
            for k in [k for k in hits if k[1] == KICK and 0 < abs(k[0] - q) <= 0.5]:
                del hits[k]
            put(q, KICK, 42 + 40 * heat, "kick")
            if heat > 0.6 and it.drums != "hats":
                put(q, RIGHT, 30 + 38 * heat, "comp")
        for q in range(bpb):                         # the swirl runs under everything
            level = {"brushes": 1.0, "ride": 0.62, "hats": 0.7}[it.drums]
            stroke = rng.choice(SWIRL[(ctx.bar_idx * bpb + q) % 2])
            put(q, stroke, (58 if q in back else 46) * level - 4 + 42 * heat, "swirl")
        if it.fill:
            for s in self.fill(it.fill_length, heat, bpb):
                hits.setdefault((s.beat, s.key), s)
                hits[s.beat, s.key] = s
        return sorted(hits.values())

    # ----- time -------------------------------------------------------------------

    def _ride(self, ctx, it, back, put) -> None:
        heat, rng = it.heat, self.rng
        if ctx.bar_idx % 2 == 0:                     # a ride pattern lasts two bars
            r = rng.random() + 0.25 * (it.busy - 0.5)
            self._skips = (1.5, 3.5) if r > 0.5 else (3.5,) if r > 0.28 else (1.5,) if r > 0.15 else ()
        accent = (0, 8, 2, 9)
        for q in range(ctx.beats_per_bar):
            key = RIDE_INNER if q in (0, 2) and rng.random() < 0.15 else RIDE
            put(q, key, 38 + 42 * heat + accent[q % 4], "time")
        for q in self._skips:
            put(q, RIDE, 27 + 41 * heat, "time")
        if heat > 0.55:                              # louder playing must not lose the backbeat
            for q in back:
                put(q, LEFT, 20 + 38 * heat, "comp")

    def _jazz(self, ctx, it, back, put) -> None:
        """Right-hand taps in the ride rhythm; the left hand is the swirl."""
        heat, rng = it.heat, self.rng
        taps = {0: 34, 1: 48, 2: 36, 3: 50} if ctx.beats_per_bar == 4 else {0: 40, 1: 42, 2: 44}
        for q, v in taps.items():
            if q in back or rng.random() < 0.95:
                put(q, RIGHT, v - 3 + 28 * heat, "time")
        for q, v in ((1.5, 28), (3.5, 31)):
            if rng.random() < 0.6 + 0.3 * it.busy:
                put(q, RIGHT, v - 3 + 23 * heat, "time")

    def _train(self, ctx, it, back, put) -> None:
        """Running eighths under a strong backbeat: right for percussive playing."""
        heat, busy, rng = it.heat, it.busy, self.rng
        for j in range(2 * ctx.beats_per_bar):
            q = j / 2
            if q in back:
                put(q, RIGHT, 45 + 45 * heat, "time")
            elif rng.random() < (0.5 + 0.45 * busy if j % 2 else 0.85):
                lean = 5 if q % 2 == 1.5 else 0      # the pull into beats 3 and 1
                put(q, LEFT if j % 2 else RIGHT, 20 + 22 * heat + lean, "time")

    # ----- comping ------------------------------------------------------------------

    def _comp(self, ctx, it, put) -> None:
        heat, busy, rng, bpb = it.heat, it.busy, self.rng, ctx.beats_per_bar
        if it.cell:                                  # he has a particular idea this time
            self._cell, self._cell_left, self._cell_bar = it.cell, 4, 0
        elif self._cell_left <= 0 or it.section_start:
            # Something he is not already playing, and not the idea we just had.
            free = lambda c: sum(q in it.his_spots for q in c) + (2 if c == self._cell else 0) + rng.random() * 1.5
            self._cell = min(CELLS, key=free)
            self._cell_left, self._cell_bar = rng.choice((2, 4)), 0
            n = 2 if busy < 0.35 else 4 if busy < 0.75 else len(TRAIN_KICKS)
            self._kicks = rng.choice(TRAIN_KICKS[:n])
        bar = self._cell_bar % 2
        repeat = self._cell_bar >= 2
        self._cell_bar += 1
        self._cell_left -= 1

        if it.driving and it.drums == "brushes":
            for q in self._kicks:
                put(q, KICK, 34 + 42 * heat, "kick")
        else:                                        # feathered: felt more than heard
            for q in range(bpb) if it.bass == "walk" else range(0, bpb, 2):
                put(q, KICK, 15 + 21 * heat + (14 if it.alone else 0), "kick")     # no bass: let it be heard
        if bpb != 4 or not it.cell and rng.random() > 0.35 + 0.6 * busy + 0.25 * it.risk:
            return                                   # leave it open
        notes = [q - 4 * bar for q in self._cell if q // 4 == bar]
        if repeat and notes and rng.random() < 0.6:  # the idea comes back a little changed
            i = rng.randrange(len(notes))
            notes[i] = max(0.5, min(3.5, notes[i] + rng.choice((-1, 1, 1))))
        for i, q in enumerate(notes):
            vel = 24 + 38 * heat + (7 if i == len(notes) - 1 else 0)
            if rng.random() < 0.3:
                put(q, KICK, vel + 6, "comp")
            else:
                put(q, LEFT, vel, "comp")

    # ----- marking the form -----------------------------------------------------------

    def _downbeat(self, ctx, it, put) -> None:
        heat, landing, self.landing = it.heat, self.landing, None
        cymbal = self.rng.choice((CRASH, CRASH_2))
        if landing is not None:                      # a fill has to land
            put(0, KICK, min(104, landing + 4), "kick")
            if it.section_start or heat > 0.68:
                put(0, cymbal, 37 + 32 * heat, "crash")
            else:
                put(0, RIDE if it.drums == "ride" else RIGHT, 48 + 42 * heat, "time")
        elif it.section_start and heat > 0.5:
            put(0, cymbal if heat > 0.6 or it.chorus_start else RIDE_BELL, 35 + 30 * heat, "crash")
            put(0, KICK, 38 + 40 * heat, "kick")

    def fill(self, length: float, heat: float, bpb: int) -> list[Stroke]:
        """A fill of about ``length`` beats up to the barline."""
        size = max((n for n in FILLS if n <= max(1.0, length)), default=1.0)
        shape = self.rng.choice(FILLS[size][:1] if heat < 0.35 else FILLS[size])
        start = bpb - shape[0][0]
        out = []
        for before, key in shape:
            q = bpb - before
            accent = 5 if abs(q - round(q)) < 0.01 else 0
            out.append(Stroke(q, key, 34 + 50 * heat + 6 * (q - start) + accent, "fill"))
        self.landing = out[-1].velocity
        return out

    def answer(self, spots: list[tuple[float, float]], heat: float) -> list[Stroke]:
        """Give his own rhythm back to him: ``spots`` are (beat, accent 0..1)."""
        keys = [LEFT, RIGHT, LEFT, TOM_HIGH, RIGHT, TOM_MID, LEFT, TOM_LOW]
        out = [Stroke(q, TOM_LOW if i == len(spots) - 1 and len(spots) > 2 else keys[i % len(keys)],
                      34 + 42 * heat + 16 * a, "fill") for i, (q, a) in enumerate(spots)]
        return out

    def solo(self, ctx: "BarContext", it: "Intent", bar: int, of: int, his: Sequence[float] = ()) -> list[Stroke]:
        """One bar of a drum solo of ``of`` bars: an idea, the idea moved around the
        drums, then building into a fill that hands the time back."""
        bpb, heat, rng = ctx.beats_per_bar, it.heat, self.rng
        if his and bar == 0:
            self._motif = list(his)              # his own rhythm, to be moved around the drums
        elif bar % 2 == 0 or not self._motif:
            cells = ((0,), (0, .5), (.5,), (0, T, 2 * T), (0, 2 * T), (2 * T,), ())
            weights = (3, 4, 2, 1 + 3 * it.busy, 3, 2, 1.5)
            self._motif = [q + c for q in range(bpb) for c in rng.choices(cells, weights)[0]] or [0.0, 1.5]
        hands = ((LEFT, RIGHT, LEFT, LEFT), (TOM_HIGH, LEFT, TOM_MID, TOM_LOW), (LEFT, TOM_HIGH, RIGHT, TOM_LOW))
        keys = hands[0] if bar == 0 else rng.choice(hands[1:])
        rise = 7 * bar / max(1, of - 1)
        put = {}
        for i, q in enumerate(self._motif):
            accent = 14 if q % 1 and (i + 1 == len(self._motif) or self._motif[i + 1] - q > 0.4) else 7 if q in (0, 2) else 0
            put[q] = Stroke(q, keys[i % len(keys)], 33 + 38 * heat + rise + accent, "solo")
        if bar == of - 1:
            closing = self.fill(2.5 if bpb >= 4 else 1.5, min(1.0, heat + 0.1), bpb)
            first = closing[0].beat
            put = {q: s for q, s in put.items() if q < first - 0.01}
            put.update({s.beat: s for s in closing})
        out = list(put.values())
        out += [Stroke(q, HAT, 44 + 30 * heat, "solo") for q in ((1, 3) if bpb == 4 else range(1, bpb))]
        out += [Stroke(q, KICK, 38 + 34 * heat, "solo") for q in ((0,) if bar % 2 else (0, bpb - 1.5)) if q not in put or q == 0]
        if bar == 0:
            out.append(Stroke(0, CRASH, 36 + 34 * heat, "crash"))
        return sorted(out)

    def ending(self, heat: float) -> list[Stroke]:
        """One last hit, left to ring."""
        return [Stroke(0, KICK, 63 + 25 * heat, "kick"), Stroke(0, CRASH, 43 + 32 * heat, "crash"),
                Stroke(0, SWIRL[0][0], 50 + 38 * heat, "swirl"), Stroke(1, SWIRL[1][0], 37 + 32 * heat, "swirl")]
