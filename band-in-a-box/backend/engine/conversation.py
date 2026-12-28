"""What a musician with something to say does with it. Used only by personalities that
have these traits; everybody else never comes here, and their notes stay as they were.

- **sings**: when the pianist leaves a gap, the bass answers: his own rhythm and the shape
  of his line, moved to the chords of the moment and up where a bass can sing. In a long
  rest the idea is developed, two bars of it and then at least two of time.
- **holds**: a phrase over one note, for as long as that note belongs to the chords.
- **opens**: the time is broken up. The cymbal plays a two-bar melody of its own instead
  of the pattern; the bass walks later (or, below nought, sooner).
- **echoes**: the drummer comps with the rhythm the pianist just played.
- **over**: comping in threes, across the barline.
- **arc**: a slow rise and fall over many choruses that all who have it share.

Everything is decided with the musician's private dice from what has already sounded.
"""
from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING, Sequence

from .drummer import HAT, KICK, RIDE, RIGHT, Stroke
from .harmony import harmony_of

if TYPE_CHECKING:
    from .bassist import Bassist, Note
    from .style_reactive import BarContext

Said = tuple[tuple[float, int], ...]       # his phrase: (beat of the bar it began in, key)

ROOM = 0.7                       # beats of silence before anyone thinks he has finished
SING_LOW, SING_HIGH = 38, 58     # D2 to Bb3: high for a bass, still on every bass
HELD_BARS = 4
LIFT = (0, 4, -3, 7)             # where the next telling of an idea starts
ARC_BARS = 72                    # one rise and fall, about two minutes at a medium tempo
# Three against four, over two bars.
OVER = ((2.0, 5.0), (2.5, 5.5), (1.0, 4.0, 7.0), (0.5, 3.5, 6.5), (1.5, 3.0, 4.5, 6.0, 7.5))
# Cymbal melodies over two bars.
OPEN_TIME = ((0, 1.5, 3, 4, 5.5, 7), (0, 1, 2.5, 3.5, 5, 6, 7.5), (0, 1.5, 2, 3.5, 5, 6.5, 7), (0, 2, 3, 3.5, 5, 5.5, 7))


def arc(bar: int) -> float:
    """-1 at the start, 1 at the height of it, and back."""
    return -math.cos(2 * math.pi * bar / ARC_BARS)


def fits(pc: int, chords: Sequence) -> bool:
    """May this note be held under all of these chords?"""
    return all(pc in h.scale or pc in h.tones for h in map(harmony_of, chords))


def rhythm(said: Said, bpb: int) -> tuple[float, ...]:
    """The places in the bar his phrase used, as a comping idea over two bars."""
    if len(said) < 2:
        return ()
    first = int(said[0][0] // bpb) * bpb
    return tuple(sorted({q - first for q, _ in said if 0 <= q - first < 2 * bpb}))


def sing(player: "Bassist", ctx: "BarContext", notes: list["Note"], said: Said, dice: random.Random, told: int = 0) -> list["Note"]:
    """The bar's downbeat as written, and then his phrase as the bass would say it.
    ``told``: how often it has said this already, so that it goes somewhere with it."""
    bpb = ctx.beats_per_bar
    said = said[-7:]
    if told >= 2 and len(said) > 4:              # a part of it says it too
        said = said[:4] if told % 2 else said[-4:]
    if len(said) < 3 or not notes:
        return notes
    # The same places in the beat, starting once the downbeat has been heard.
    began = said[0][0]
    shift = 1 + (began % 1) - began
    if shift + said[-1][0] > bpb + 1.5:          # long: start it at once
        shift -= 0.5 if began % 1 else 0
    pushed = [n for n in notes if n[0] >= bpb - 0.5 and player._pushed is not None]
    end = bpb - 0.6 if pushed else bpb - 0.01
    line = [(q + shift, p) for q, p in said if q + shift < end]
    if len(line) < 2:
        return notes
    starts, at = [], 0
    for c, n in zip(ctx.chords, ctx.splits):
        starts.append((at, harmony_of(c)))
        at += n

    def near(target: float, wanted, avoid: int | None = None) -> int:
        choice = [p for p in range(SING_LOW, SING_HIGH + 1) if p % 12 in wanted and p != avoid]
        return min(choice, key=lambda p: (abs(p - target), p))

    turned = -1 if dice.random() < 0.3 else 1     # sometimes upside down
    out = [n for n in notes if n[0] < line[0][0] - 0.01]
    if out:
        b, length, p, v = out[-1]
        out[-1] = (b, min(length, line[0][0] - b - 0.05), p, v)
    pitch, same = None, 0
    for i, (q, his) in enumerate(line):
        h = [h for at, h in starts if at <= q + 0.01][-1]
        last = i == len(line) - 1
        if pitch is None:
            pitch = near(max(42, min(52, max(43, min(50, player._last + 7)) + LIFT[told % len(LIFT)])), h.tones)
        else:
            step = max(-7, min(7, turned * (his - line[i - 1][1])))
            if step == 0 and same:               # one repeated note is an idea, three are a doorbell
                step = 2 if pitch < 48 else -2
            wanted = h.tones if last or q in (0, 2) else h.scale | h.tones
            before = pitch
            pitch = near(pitch + step, wanted, pitch if step else None)
            same = same + 1 if pitch == before else 0
        room = (line[i + 1][0] if not last else min(end, q + 1.4)) - q
        out.append((q, max(0.2, min(1.4, room * 0.92)), pitch, 6 if last or i == 0 else 2))
    player._last = pushed[-1][2] if pushed else max(28, min(51, pitch))
    player._move = 0
    return sorted(out + pushed)


def open_time(strokes: list[Stroke], pattern: Sequence[float], bar: int, bpb: int = 4) -> list[Stroke]:
    """The right hand plays a melody on the cymbal instead of the pattern."""
    hand = [s for s in strokes if s.layer == "time" and s.key in (RIDE, RIGHT)]
    if not hand:
        return strokes
    key = max((s.key for s in hand), key=[s.key for s in hand].count)
    loud = sum(s.velocity for s in hand) / len(hand)
    spots = [q - bpb * bar for q in pattern if q // bpb == bar and q - bpb * bar < bpb - 0.01]
    if not spots:
        return strokes
    kept = [s for s in strokes if s not in hand]
    return sorted(kept + [Stroke(float(q), key, loud + (7 if i == len(spots) - 1 else 3 if q % 1 == 0 else -3), "time")
                          for i, q in enumerate(spots)])


def waltz_time(strokes: list[Stroke]) -> list[Stroke]:
    """A real jazz waltz: hi-hat on 2 (not 2 and 3), feathered kick on 1 (not 1 and 3)."""
    return [s for s in strokes if not (s.layer == "time" and s.key == HAT and s.beat >= 1.9)
            and not (s.layer == "kick" and s.key == KICK and s.beat >= 1.9 and s.velocity < 35)]


__all__ = ["ARC_BARS", "HELD_BARS", "OPEN_TIME", "OVER", "ROOM", "Said", "arc", "fits", "open_time", "rhythm", "sing", "waltz_time"]
