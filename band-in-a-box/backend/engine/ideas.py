"""Something the band starts by itself, for a few bars, because somebody (the AI
bandleader) thought of it: ``Tweaks.idea = (kind, first bar, bars, figure)``.

- **riff**: call and response. Bass, drums and one chording instrument play the figure
  together, then leave as long a gap for the pianist to answer.
- **vamp**: the same figure round and round, for him to play over.
- **break**: one hit, then silence. He is alone until the drums bring everybody back.
- **drums_out**, **bass_out**: one of them stops, and the other carries on.
- **pedal**: the bass stays on one note.
- **bass_solo**: the bass sings the figure and develops it; everybody else keeps down.

A figure is ``((beat, semitones above the root), ...)`` over one or two bars. It is fitted to
the chord of the moment, so it can never be out of the harmony. No idea, no difference.
"""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, NamedTuple, Sequence

from .harmony import harmony_of

if TYPE_CHECKING:
    from .style_reactive import BandEvent, BarContext, Intent

KINDS = ("riff", "vamp", "break", "drums_out", "bass_out", "pedal", "bass_solo")
WITH_FIGURE = ("riff", "vamp", "bass_solo")
LOW, HIGH = 31, 57               # where a bass plays a riff
Figure = tuple[tuple[float, int], ...]


class Now(NamedTuple):
    kind: str
    at: int                      # which bar of it this is
    of: int
    figure: Figure
    turn: int = 0                # how often the figure has come round
    bar: int = 0                 # which bar of the figure; -1 while he answers


def current(idea: Sequence, bar: int, bpb: int) -> Now | None:
    """What the idea means for this bar, or None."""
    if not idea or idea[0] not in KINDS or not 0 <= bar - idea[1] < idea[2]:
        return None
    kind, at = idea[0], bar - idea[1]
    figure = tuple((float(q), int(p)) for q, p in idea[3]) if len(idea) > 3 else ()
    if kind in WITH_FIGURE and len(figure) < 2:
        return None
    if kind == "riff":
        long = 1 + (max(q for q, _ in figure) >= bpb)
        turn, k = divmod(at, 2 * long)
        return Now(kind, at, idea[2], figure, turn, k if k < long else -1)
    if kind == "vamp":
        long = 1 + (max(q for q, _ in figure) >= bpb)
        return Now(kind, at, idea[2], figure, at // long, at % long)
    return Now(kind, at, idea[2], figure)


def bend(it: "Intent", now: Now, bpb: int) -> "Intent":
    """The band's plan with the idea in it."""
    if now.kind == "pedal":
        return replace(it, bass="pedal", idea=now.kind)
    if now.kind == "bass_solo":
        return replace(it, heat=min(it.heat, 0.42), drums="brushes" if it.drums in ("ride", "brushes") else it.drums, fill="", fill_length=0.0, idea=now.kind)
    if now.kind in ("riff", "vamp"):
        if now.bar < 0:                          # his turn: keep time and keep down
            return replace(it, heat=0.85 * it.heat, busy=0.7 * it.busy, fill="", fill_length=0.0, idea="answer")
        hits = tuple(sorted({q - now.bar * bpb for q, _ in now.figure if 0 <= q - now.bar * bpb < bpb}))
        return replace(it, hits=hits, fill="", fill_length=0.0, idea=now.kind)
    return replace(it, fill="", fill_length=0.0, idea=now.kind)


def line(now: Now, ctx: "BarContext", up: int = 0) -> list[tuple[float, float, int, int]]:
    """This bar of the figure as (beat, length, pitch, extra loudness)."""
    if now.kind not in ("riff", "vamp") or now.bar < 0:
        return []
    bpb = ctx.beats_per_bar
    starts, at = [], 0
    for c, n in zip(ctx.chords, ctx.splits):
        starts.append((at, harmony_of(c)))
        at += n
    spots = [(q - now.bar * bpb, p) for q, p in now.figure if 0 <= q - now.bar * bpb < bpb]
    final = max(q for q, _ in now.figure)
    out = []
    for i, (q, step) in enumerate(spots):
        h = [h for b, h in starts if b <= q + 0.01][-1]
        end = q + now.bar * bpb == final
        if end and now.turn % 2:                 # the second time it ends as a question
            step += 5 if step < 5 else -5
        root = next(p for p in range(LOW + 2, LOW + 14) if p % 12 == h.root % 12)
        wanted = h.tones if end or q % bpb == 0 else h.scale | h.tones
        pitch = min((p for p in range(LOW, HIGH + 1) if p % 12 in wanted), key=lambda p: (abs(p - root - step), p))
        room = (spots[i + 1][0] if i + 1 < len(spots) else bpb) - q
        out.append((q, max(0.2, min(1.3, 0.85 * room)), pitch + up, 8 if end or q % 1 else 5))
    return out


def silence(now: Now, events: list["BandEvent"], ms_per_beat: float, bpb: int) -> list["BandEvent"]:
    """Leave out whoever has stopped."""
    if now.kind not in ("break", "drums_out", "bass_out"):
        return [e for e in events if now.kind != "bass_solo" or e.layer != "part"]
    last = now.at == now.of - 1
    out = []
    for e in events:
        beat, drum = e.t_offset_ms / ms_per_beat, e.channel_kind in ("drums", "perc")
        stops = now.kind == "break" or (now.kind == "drums_out") == drum and (drum or e.channel_kind == "bass")
        if not stops or now.at == 0 and beat < 0.2 or last and drum and beat > bpb - 1.1:
            out.append(replace(e, duration_ms=min(e.duration_ms, int(0.4 * ms_per_beat))) if stops and not drum else e)
    return out


CHANGES = ("as_is", "stretch", "squeeze", "fragment", "upside_down", "higher")


def told_again(said: Sequence[Sequence[float]], change: str, bpb: int) -> Figure:
    """One of his own phrases as a figure: the same, or changed the way a player would."""
    if len(said) < 2:
        return ()
    first = said[0][0] // bpb * bpb
    notes = [(q - first, max(-12, min(12, int(p - said[0][1])))) for q, p in said]
    if change == "fragment":
        notes = notes[:max(3, len(notes) // 2)]
    elif change == "upside_down":
        notes = [(q, -p) for q, p in notes]
    elif change == "higher":
        notes = [(q, p + 5) for q, p in notes]
    if change in ("stretch", "squeeze"):
        by = 2 if change == "stretch" else 0.5
        notes = [(notes[0][0] % 1 + (q - notes[0][0]) * by, p) for q, p in notes]
    return tidy(notes, bpb)


def tidy(notes: Sequence[Sequence[float]], bpb: int) -> Figure:
    """In eighths, inside two bars, one note at a time, eight at the most."""
    put: dict[float, int] = {}
    for q, p in notes:
        q = round(float(q) * 2) / 2
        if 0 <= q < 2 * bpb and q not in put:
            put[q] = max(-12, min(19, int(p)))
    got = tuple(sorted(put.items()))[:8]
    return got if len(got) >= 2 else ()


def swung(figure: Figure) -> Figure:
    """A figure that sits square on the beats, pushed off them: every second note comes early."""
    if len(figure) < 3 or any(q % 1 for q, _ in figure):
        return figure
    return tuple((q - 0.5 if i % 2 else q, p) for i, (q, p) in enumerate(figure))


__all__ = ["CHANGES", "Figure", "KINDS", "Now", "WITH_FIGURE", "bend", "current", "line", "silence", "swung", "tidy", "told_again"]
