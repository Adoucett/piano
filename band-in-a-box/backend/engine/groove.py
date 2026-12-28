"""Players for every feel that is not swing, and for the chording instruments.

Patterns are written as text, one character a step, so a groove can be read and
changed at a glance. ``|`` and spaces are ignored; a pattern can be any number of
bars long and is cut to the length of the bar being played.

Drums and percussion, one line per key::

    X accent   x normal   o ghost   ? a ghost note, half the time   . nothing

Bass::

    R root   r soft root   5 fifth   4 the fifth below   8 octave   3 third   7 seventh
    a a step into the next chord   A the next chord's root, early   x dead note
    - keep holding   . silence

Chords::

    X accent   x normal   o soft   A the next chord, early   0-7 one note of the chord
    - keep holding   . silence

Each player has several patterns, from sparse to dense, and picks by how busy the
player is: the rhythm section goes with them, the chords make room for them.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import TYPE_CHECKING, Iterator, Mapping, NamedTuple, Sequence

from .bassist import HIGH, LOW, Bassist, Note
from .drummer import CRASH, CRASH_2, HAT, KICK, LEFT, RIDE, RIGHT, TOM_HIGH, TOM_LOW, TOM_MID, Drummer, Stroke
from .harmony import Harmony, harmony_of

if TYPE_CHECKING:
    from .style_reactive import BarContext, Intent

# General MIDI drum keys, by the names used in genres.py.
KEYS = dict(kick=36, rim=37, snare=38, clap=39, hat=42, pedal=44, open=46, ride=51, bell=53, tamb=54,
            cowbell=56, tom1=48, tom2=45, tom3=41, bongo_hi=60, bongo_lo=61, conga_mute=62, conga=63,
            tumba=64, timbale_hi=65, timbale_lo=66, agogo_hi=67, agogo_lo=68, cabasa=69, shaker=82,
            guiro=73, guiro_long=74, claves=75, block_hi=76, block_lo=77, triangle=81, surdo=41)
HATS = frozenset({HAT, KEYS["hat"], KEYS["pedal"], KEYS["open"]})
SNARE = KEYS["snare"]

Lines = Mapping[str, str]


def steps_of(text: str) -> str:
    return "".join(c for c in text if c not in "| \n")


@dataclass(frozen=True)
class DrumGroove:
    patterns: tuple[Lines, ...]
    steps: int = 4               # per beat: 4 sixteenths, 3 triplets, 2 eighths
    meter: int = 4               # beats per bar the patterns are written for
    crash: bool = True


@dataclass(frozen=True)
class BassGroove:
    patterns: tuple[str, ...]
    steps: int = 4
    meter: int = 4
    low: int = LOW
    centre: float = 33.0


@dataclass(frozen=True)
class Part:
    """One more instrument in a genre's band."""
    slot: str                    # keys, keys2, guitar, pad, lead, perc
    name: str
    program: int
    patterns: tuple = ()         # texts, or for perc one mapping of lines each
    voicing: str = "rootless"
    low: int = 52
    high: int = 74
    steps: int = 2
    meter: int = 4
    level: float = 0.0           # velocity offset
    pan: int = 64
    strum: float = 0.0           # ms between strings
    on: bool = True              # playing when the genre is picked
    length: float = 0.92         # how much of its time a note sounds
    from_heat: float = 0.0       # sits out below this
    rests: float = 0.0           # how often it leaves a two-bar phrase empty


class Cue(NamedTuple):
    beat: float
    length: float
    pitch: int
    velocity: float
    delay_ms: float = 0.0


def _bar_steps(text: str, bar: int, bpb: int, meter: int, steps: int) -> Iterator[tuple[int, str]]:
    """The characters of one bar, repeating or cutting beats to fit another meter."""
    text = steps_of(text)
    per_bar = meter * steps
    start = (bar % max(1, len(text) // per_bar)) * per_bar
    for i in range(bpb * steps):
        yield i, text[(start + i % per_bar) % len(text)]


def _strength(c: str, heat: float, rng: random.Random, ghosts: float = 0.5) -> float | None:
    if c == "X":
        return 58 + 46 * heat
    if c == "x":
        return 40 + 44 * heat
    if c == "o" or (c == "?" and rng.random() < ghosts):
        return 17 + 26 * heat
    return None


def _chord_at(ctx: "BarContext", beat: float) -> tuple[Harmony, Harmony, float]:
    """(chord sounding at a beat, the one after it, where that one starts)"""
    at = 0
    for i, (c, n) in enumerate(zip(ctx.chords, ctx.splits)):
        if beat < at + n - 0.01:
            following = ctx.chords[i + 1] if i + 1 < len(ctx.chords) else ctx.next_chord or ctx.chords[0]
            return harmony_of(c), harmony_of(following), float(at + n)
        at += n
    last = harmony_of(ctx.chords[-1])
    return last, harmony_of(ctx.next_chord) if ctx.next_chord else last, float(ctx.beats_per_bar)


def _pick(n: int, level: float, rng: random.Random) -> int:
    """A pattern near ``level`` (0 sparse .. 1 dense), not always the same one."""
    return max(0, min(n - 1, round(level * (n - 1) + rng.uniform(-0.45, 0.45))))


# ---------------------------------------------------------------------------
# Drums
# ---------------------------------------------------------------------------

# Fills in sixteenths: (beats before the barline, key), shortest first.
FILLS_16: dict[float, tuple[tuple[tuple[float, int], ...], ...]] = {
    1.0: (((.5, SNARE), (.25, SNARE)),
          ((1, SNARE), (.5, SNARE), (.25, TOM_LOW)),
          ((.75, SNARE), (.5, SNARE), (.25, TOM_HIGH))),
    1.5: (((1.5, SNARE), (1, SNARE), (.5, TOM_LOW)),
          ((1.25, SNARE), (1, SNARE), (.75, TOM_HIGH), (.5, TOM_MID), (.25, TOM_LOW)),
          ((1.5, SNARE), (1.25, SNARE), (.75, SNARE), (.5, TOM_MID), (.25, TOM_LOW))),
    2.5: (((2, SNARE), (1.5, SNARE), (1, TOM_HIGH), (.5, TOM_LOW)),
          ((2, SNARE), (1.75, SNARE), (1.5, TOM_HIGH), (1.25, TOM_HIGH), (1, TOM_MID), (.75, TOM_MID), (.5, TOM_LOW), (.25, TOM_LOW)),
          ((2.5, SNARE), (2.25, SNARE), (1.75, SNARE), (1.5, SNARE), (1, TOM_HIGH), (.75, TOM_MID), (.25, TOM_LOW)),
          ((2, SNARE), (1.5, SNARE), (1.25, SNARE), (.75, SNARE), (.5, SNARE), (.25, SNARE))),
}


class GrooveDrummer(Drummer):
    """Plays a written groove, but fills, answers and catches accents like the
    jazz drummer does."""

    def __init__(self, rng: random.Random, groove: DrumGroove) -> None:
        super().__init__(rng)
        self.groove = groove
        self._at = 0

    def play(self, ctx: "BarContext", it: "Intent") -> list[Stroke]:
        if it.drums == "none":
            self.landing = None
            return []
        if it.drums not in ("groove", "hats"):       # someone asked for the jazz drummer
            return [self._on_kit(s) for s in super().play(ctx, it)]
        g, bpb, heat, rng = self.groove, ctx.beats_per_bar, it.heat, self.rng
        if it.since_start % 4 == 0 or not 0.12 < it.busy < 0.88:
            self._at = _pick(len(g.patterns), 0.65 * it.busy + 0.5 * (heat - 0.25), rng)
        hits: dict[tuple[float, int], Stroke] = {}
        for name, text in g.patterns[min(self._at, len(g.patterns) - 1)].items():
            key = KEYS[name]
            if it.drums == "hats" and key not in HATS:
                continue
            layer = "kick" if key == KICK else "comp" if name in ("snare", "rim", "clap") else "time"
            for i, c in _bar_steps(text, it.since_start, bpb, g.meter, g.steps):
                vel = _strength(c, heat, rng, 0.5 + 0.35 * it.risk)
                if vel is not None:
                    if it.alone and key == KICK:     # no bass: the kick is the bottom of the band
                        vel += 8
                    hits[i / g.steps, key] = Stroke(i / g.steps, key, vel, layer)
        if it.drums != "hats":
            if it.risk > 0 and g.steps == 4 and SNARE in {k for _, k in hits} and rng.random() < 0.6 * it.risk:
                q = rng.choice((0.75, 1.75, 2.25, 2.75, 3.25, 3.75))     # a ghost note nobody wrote down
                if q < bpb and (q, SNARE) not in hits:
                    hits[q, SNARE] = Stroke(q, SNARE, 19 + 26 * heat, "comp")
            for q in it.hits:                        # accents he keeps repeating
                if (q, KICK) not in hits:
                    hits[q, KICK] = Stroke(q, KICK, 42 + 40 * heat, "kick")
            landing, self.landing = self.landing, None
            if g.crash and heat > 0.45 and (landing is not None or it.section_start):
                if it.section_start or heat > 0.7:
                    key = rng.choice((CRASH, CRASH_2))
                    hits[0.0, key] = Stroke(0, key, 36 + 38 * heat, "crash")
        if it.fill:
            for s in self.fill(it.fill_length, heat, bpb):
                hits[s.beat, s.key] = s
        return sorted(hits.values())

    def fill(self, length: float, heat: float, bpb: int) -> list[Stroke]:
        if self.groove.steps != 4:
            return [self._on_kit(s) for s in super().fill(length, heat, bpb)]
        size = max((n for n in FILLS_16 if n <= max(1.0, length)), default=1.0)
        shape = self.rng.choice(FILLS_16[size][:1] if heat < 0.35 else FILLS_16[size])
        first = shape[0][0]
        out = [Stroke(bpb - b, key, 38 + 48 * heat + 5 * (first - b) + (5 if b % 1 == 0 else 0), "fill")
               for b, key in shape]
        self.landing = out[-1].velocity
        return out

    def answer(self, spots, heat):
        return [self._on_kit(s) for s in super().answer(spots, heat)]

    def solo(self, ctx, it, bar, of):
        return [self._on_kit(s) for s in super().solo(ctx, it, bar, of)]

    def ending(self, heat):
        return [Stroke(0, KICK, 63 + 25 * heat, "kick"), Stroke(0, CRASH, 45 + 34 * heat, "crash"),
                Stroke(0, SNARE, 45 + 34 * heat, "comp")]

    @staticmethod
    def _on_kit(s: Stroke) -> Stroke:
        """The brush kit's right hand is a plain snare here."""
        return s._replace(key={RIGHT: SNARE, LEFT: SNARE, HAT: KEYS["pedal"]}.get(s.key, s.key))


# ---------------------------------------------------------------------------
# Bass
# ---------------------------------------------------------------------------

class GrooveBassist(Bassist):
    def __init__(self, rng: random.Random, groove: BassGroove) -> None:
        super().__init__(rng)
        self.groove = groove
        self._centre = groove.centre
        self._at = 0

    def play(self, ctx: "BarContext", it: "Intent") -> list[Note]:
        if it.bass != "groove":
            return super().play(ctx, it)
        g, bpb = self.groove, ctx.beats_per_bar
        if it.since_start % 4 == 0 or not 0.12 < it.busy < 0.88:
            self._at = _pick(len(g.patterns), 0.65 * it.busy + 0.5 * (it.heat - 0.25) + (0.2 if it.alone else 0.0), self.rng)
        text = g.patterns[min(self._at, len(g.patterns) - 1)]
        cells = [c for _, c in _bar_steps(text, it.since_start, bpb, g.meter, g.steps)]
        after = [c for _, c in _bar_steps(text, it.since_start + 1, bpb, g.meter, g.steps)]

        # A chord that starts where the pattern has nothing still needs its root.
        at = 0
        for n in ctx.splits[:-1]:
            at += n
            i = at * g.steps
            early = "A" in cells[max(0, i - g.steps):i]
            if i < len(cells) and cells[i] in ".-" and not early:
                cells[i] = "R"
                if i + 1 < len(cells) and cells[i + 1] == ".":
                    cells[i + 1] = "-"

        for q in it.locks:                           # a bassist who listens to the drummer meets the kick
            i = round(q * g.steps)
            if i < len(cells) and cells[i] == "." and abs(i / g.steps - q) < 0.01:
                cells[i] = "r"
        if it.risk > 0 and cells[-1] in ".-" and "A" not in cells[-g.steps:] and self.rng.random() < 0.5 * it.risk:
            cells[-1] = "a"                          # a step into the next chord that is not in the pattern

        out: list[Note] = []
        centre = self._centre = g.centre + it.register
        root = self._near(harmony_of(ctx.chords[0]).bass, centre, self._last)
        for i, c in enumerate(cells):
            if c in ".-":
                continue
            beat = i / g.steps
            here, following, _ = _chord_at(ctx, beat)
            root = self._near(here.bass, centre, root)
            end = i + 1
            while end < len(cells) and cells[end] == "-":
                end += 1
            length = (end - i) / g.steps
            if c == "A" and end == len(cells):       # rings over the barline until the bass moves
                over = next((k for k, x in enumerate(after) if x not in ".-"), 0)
                length += min(over, g.steps) / g.steps
            pitch, extra = self._degree(c, here, following, root), {"R": 3, "8": 2, "A": 4, "r": -9, "x": -17}.get(c, 0)
            out.append((beat, 0.12 if c == "x" else length * 0.93, pitch, extra + (3 if beat % 2 == 0 else 0)))
        if out:
            self._last = out[-1][2]
            self._was = harmony_of(ctx.chords[-1])
        self._pushed = None
        return out

    def _near(self, pc: int, centre: float, last: int) -> int:
        low = self.groove.low
        return min((p for p in range(low, HIGH) if p % 12 == pc % 12), key=lambda p: abs(p - centre) + 0.3 * abs(p - last))

    def _degree(self, c: str, h: Harmony, following: Harmony, root: int) -> int:
        low, high = self.groove.low, HIGH
        up = lambda pc: root + (pc - root) % 12
        fit = lambda p: p - 12 if p >= high else p + 12 if p < low else p
        if c in "Rrx":
            return root
        if c == "8":
            return root + 12 if root + 12 < high + 3 else root
        if c == "5":
            return fit(up(h.fifth))
        if c == "4":
            return fit(up(h.fifth) - 12)
        if c == "3":
            third = next(((h.root + n) % 12 for n in (4, 3, 5) if (h.root + n) % 12 in h.tones), h.fifth)
            return fit(up(third))
        if c == "7":
            passing = 10 if h.third == 3 and (h.root + 10) % 12 in h.scale else 9      # a triad has none of its own
            top = next(((h.root + n) % 12 for n in (10, 11, 9) if (h.root + n) % 12 in h.tones), (h.root + passing) % 12)
            return fit(up(top) if up(top) < high else up(top) - 12)
        target = self._near(following.bass, self._centre, root)
        if c == "A":
            return target
        if c == "a":                                  # from the side we are on, in the key if it can be
            side = -1 if root <= target else 1
            for n in (1, 2) if self.rng.random() < 0.5 else (2, 1):
                p = target + side * n
                if low <= p < high and (n == 1 or p % 12 in h.scale):
                    return p
            return fit(target + side)
        raise ValueError(f"unknown bass step {c!r}")


# ---------------------------------------------------------------------------
# Chords
# ---------------------------------------------------------------------------

def _has(h: Harmony, *steps: int) -> int | None:
    return next(((h.root + n) % 12 for n in steps if (h.root + n) % 12 in h.tones), None)


def colours(h: Harmony, kind: str) -> list[int]:
    """The notes a chording instrument plays for a chord, as pitch classes.

    ``rootless`` has the colour: every tension in the symbol is in it, in place of the
    fifth and then of the ninth. ``seventh`` and ``shell`` never had a ninth, but their
    fifth makes way for a #11 or b13."""
    up = lambda n: (h.root + n) % 12
    third = up(h.third) if h.third is not None else _has(h, 4, 3, 5)
    seventh = up(h.seventh) if h.seventh is not None else _has(h, 10, 11, 9)       # a triad may have one in the bass
    if kind == "power":
        got = [h.root, h.fifth]
    elif kind == "triad" or (seventh is None and kind in ("seventh", "shell")):
        got = [h.root, third, h.fifth]
    elif kind in ("seventh", "shell"):
        bent = next((up(n) for n in h.tensions if n in (6, 8)), h.fifth) if h.fifth == up(7) else h.fifth
        got = [h.root, third, bent, seventh] if kind == "seventh" else [third, seventh, bent]
    elif kind == "octave" or third is None:
        got = [h.root] if kind == "octave" else [h.root, h.fifth]
    else:                                             # rootless: 3 5 7 9, the pianist's left hand
        got = _rootless(h, third, seventh)
    return list(dict.fromkeys(p for p in got if p is not None))


def _rootless(h: Harmony, third: int, seventh: int | None) -> list[int]:
    up = lambda n: (h.root + n) % 12
    minor, bent = h.third == 3, h.fifth != up(7)
    top, ninth = seventh, next((up(n) for n in (1, 3, 2) if n in h.tensions), None)
    if top is None:                                   # a triad: a sixth where that is harmless, or the root
        diminished = minor and h.fifth == up(6)
        top = h.root if h.tensions or h.third == 2 or h.fifth == up(8) or (minor and not diminished) else up(9)
    if ninth is None:
        no_ninth = (minor and (h.fifth == up(6) or h.seventh == 8 or (seventh is None and bent))) or (seventh is None and h.tensions)
        ninth = h.root if no_ninth else next((up(n) for n in (2, 1) if up(n) in h.scale), h.root)
    others = [up(n) for n in (6, 8, 9, 5) if n in h.tensions]
    altered = [up(n) for n in (1, 3) if n in h.tensions][:1] + [up(n) for n in (6, 8) if n in h.tensions]
    # What matters most first; four notes are enough.
    wanted = [third, top, *([h.fifth] if bent else []), *altered, *others, ninth, h.fifth]
    keep = list(dict.fromkeys(wanted))[:4]
    return [p for p in (third, h.fifth, *others, top, ninth) if p in keep]


def voice(h: Harmony, kind: str, low: int, high: int, before: Sequence[int], rng: random.Random) -> list[int]:
    """The nearest good position of a chord to the one before it."""
    pcs = sorted(colours(h, kind))
    centre = (low + high) / 2
    best: tuple[float, list[int]] | None = None
    for r in range(len(pcs)):
        order = pcs[r:] + pcs[:r]
        for start in range(low, high):
            if start % 12 != order[0]:
                continue
            close = [start]
            for pc in order[1:]:
                close.append(close[-1] + ((pc - close[-1]) % 12 or 12))
            shapes = [close]
            if len(close) == 4:                       # drop 2: opens the chord up
                shapes.append(sorted([close[0], close[1], close[2] - 12, close[3]]))
            for shape in shapes:
                if shape[0] < low or shape[-1] > high:
                    continue
                cost = 0.2 * abs(sum(shape) / len(shape) - centre) + rng.random() * 0.8
                if before:
                    cost += sum(min(abs(p - b) for b in before) for p in shape) + 0.5 * abs(shape[-1] - max(before))
                if len(shape) > 1 and shape[-1] - shape[-2] == 1:
                    cost += 3                         # no semitone rub at the top
                if best is None or cost < best[0]:
                    best = (cost, shape)
    if best:
        return best[1]
    return sorted({min((p for p in range(low, low + 12) if p % 12 == pc)) for pc in pcs})


def _sounds_like(a: Harmony, b: Harmony, kind: str) -> bool:
    """No need to move the hand: C7 to C9, but not C7 to C13."""
    return a == b and colours(a, kind) == colours(b, kind)


class Comper:
    """Chords and riffs from written rhythms, voice-led, making room for the player."""

    def __init__(self, rng: random.Random, part: Part) -> None:
        self.rng, self.part = rng, part
        self._at = 0
        self._resting = False
        self._before: list[int] = []

    def play(self, ctx: "BarContext", it: "Intent", density: float = 1.0) -> list[Cue]:
        p, rng, bpb = self.part, self.rng, ctx.beats_per_bar
        if it.since_start % 2 == 0:
            self._at = _pick(len(p.patterns), density * (0.75 - 0.5 * it.busy) + 0.35 * (it.heat - 0.4), rng)
            self._resting = rng.random() < p.rests + (0.25 if it.busy > 0.75 and p.rests else 0.0)
        if self._resting or it.heat < p.from_heat or not p.patterns:
            return []
        cells = [c for _, c in _bar_steps(p.patterns[min(self._at, len(p.patterns) - 1)], it.since_start, bpb, p.meter, p.steps)]
        out: list[Cue] = []
        base = 30 + 46 * it.heat + p.level
        chord: list[int] = []
        shown: Harmony | None = None
        i = 0
        while i < len(cells):
            c = cells[i]
            if c in ".-":
                i += 1
                continue
            beat = i / p.steps
            here, following, change = _chord_at(ctx, beat)
            h = following if c == "A" else here
            if shown is None or not _sounds_like(h, shown, p.voicing):
                chord = self._before = voice(h, p.voicing, p.low + it.register, p.high + it.register, self._before, rng)
                shown = h
            end = i + 1
            while end < len(cells) and cells[end] == "-":
                # a held chord changes with the harmony
                if c != "A" and end / p.steps >= change - 0.01 and not _sounds_like(following, here, p.voicing):
                    cells[end] = c
                    break
                end += 1
            length = max(0.1, (end - i) / p.steps * p.length)
            vel = base + {"X": 14, "A": 9, "o": -13}.get(c, 0)
            if c.isdigit():
                k = int(c)
                out.append(Cue(beat, length, chord[k % len(chord)] + 12 * (k // len(chord)), vel))
            else:
                down = beat % 1 == 0
                strings = chord if down else chord[::-1]
                out += [Cue(beat, length, n, vel - (0 if n == max(chord) else 4), j * p.strum) for j, n in enumerate(strings)]
            i = end
        return out

    def ending(self, ctx: "BarContext", it: "Intent") -> list[Cue]:
        if it.heat < self.part.from_heat:
            return []
        h = harmony_of(ctx.chords[0])
        chord = voice(h, self.part.voicing, self.part.low, self.part.high, self._before, self.rng)
        return [Cue(0, ctx.beats_per_bar - 0.3, n, 36 + 40 * it.heat + self.part.level, j * max(self.part.strum, 6)) for j, n in enumerate(chord)]


class Percussionist:
    """Congas, shakers and the like: a drum groove on an instrument of its own."""

    def __init__(self, rng: random.Random, part: Part) -> None:
        self.rng, self.part = rng, part
        self._at = 0

    def play(self, ctx: "BarContext", it: "Intent", density: float = 1.0) -> list[Cue]:
        p, rng = self.part, self.rng
        if it.since_start % 4 == 0:
            self._at = _pick(len(p.patterns), density * (0.5 * it.busy + 0.6 * (it.heat - 0.25)), rng)
        if it.heat < p.from_heat or not p.patterns:
            return []
        out = []
        for name, text in p.patterns[min(self._at, len(p.patterns) - 1)].items():
            for i, c in _bar_steps(text, it.since_start, ctx.beats_per_bar, p.meter, p.steps):
                vel = _strength(c, it.heat, rng)
                if vel is not None:
                    out.append(Cue(i / p.steps, 0.2, KEYS[name], vel + p.level))
        return out

    def ending(self, ctx: "BarContext", it: "Intent") -> list[Cue]:
        return []


def player_for(part: Part, rng: random.Random) -> "Comper | Percussionist":
    return (Percussionist if part.slot == "perc" else Comper)(rng, part)
