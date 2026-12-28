"""The musicians play to each other, not only to the same plan. Off unless
``Tweaks.interplay`` is set, and off means off: nothing here is called.

- **The drummer's fill is announced.** On those bars the drums settle first; the bass
  then keeps its beats and leaves out the ornaments, the chords stop talking, and
  the bass lands with the drums on the next downbeat.
- **The kick follows the bass** as it was really written this bar, not a guess at it.
- **The chording instruments make room**: they leave out some of what falls on the
  pianist's own rhythm when he is busy, do not double each other's notes, and sit
  above or below his hands.
- **What nobody can hear counts for nothing.** A muted player is not followed.

These change what a musician has just made, or ask for it a little higher or lower.
They use the musician's private dice, so nobody's own choices are reshuffled.
"""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Sequence

from .drummer import KICK, Stroke

if TYPE_CHECKING:
    from .bassist import Note
    from .groove import Cue
    from .musician import Musician, Stage

__all__ = ["bass_after", "comp_after", "fill_start", "kick_after", "leads", "place", "rubs", "space"]

SHIFTS = (0, 5, -5, 7, -7)       # semitones a chording instrument may move out of his way
FLOOR, CEILING = 48, 88          # but not into the bass, nor to where a chord turns to tinsel
STAY = 4                         # bars it stays there
ORNAMENT = -9                    # a bass note this much under the level is only decoration


def leads(stage: "Stage") -> bool:
    """Should the drums settle before the bass this bar?"""
    return bool(stage.plan.fill) and "drums" not in stage.absent


def fill_start(stage: "Stage") -> float | None:
    """Where this bar's fill begins, if the drummer has said so."""
    return min((s.beat for s in stage.played.get("drums", ()) if s.layer == "fill"), default=None)


def bass_after(notes: Sequence["Note"], stage: "Stage") -> list["Note"]:
    out, start = list(notes), fill_start(stage)
    if start is not None:
        plain = [n for n in out if n[0] < start - 0.01 or (n[3] > ORNAMENT and (n[0] % 1 < 0.01 or n[3] >= 4))]
        out = plain or out
    if out and out[0][0] < 0.05 and any(s.layer == "fill" for s in stage.before.get("drums", ())):
        out[0] = (*out[0][:3], out[0][3] + 5)    # land it together
    return out


def kick_after(strokes: Sequence[Stroke], stage: "Stage", heat: float, written: bool) -> list[Stroke]:
    """Meet the bass on its off-beats. ``written``: the style has a kick pattern of its
    own, which stays; it gets one note more at the most."""
    out = list(strokes)
    kit = stage.plan.drums not in ("hats", "none")
    if not kit or stage.plan.solo or fill_start(stage) is not None or not any(s.key == KICK for s in out):
        return out
    pushes = [n[0] for n in stage.played.get("bass", ()) if n[0] % 1 > 0.01 and n[3] > ORNAMENT and n[1] >= 0.28]
    pushes.sort(key=lambda q: -q)                # the one into the next bar or beat 3 matters most
    added = 0
    for q in pushes:
        near = [s for s in out if s.key == KICK and abs(s.beat - q) < 0.3]
        if near or added >= (1 if written else 2):
            continue
        # A kick of the drummer's own idea just beside it would only blur it.
        out = [s for s in out if not (s.key == KICK and s.layer == "comp" and abs(s.beat - q) <= 0.5)]
        out.append(Stroke(q, KICK, 30 + 34 * heat, "kick"))
        added += 1
    return sorted(out)


def place(who: "Musician", stage: "Stage") -> int:
    """How far this chording instrument moves away from where his hands are."""
    part, span = who.player.part, stage.span
    if part.slot == "perc":
        return 0
    if stage.here.since % STAY == 0 or who.moved is None:
        if span is None:
            who.moved = 0
        else:
            def cost(shift: int) -> float:
                low, high = part.low + shift, part.high + shift
                shared = max(0, min(high, span[1]) - max(low, span[0])) / max(1, high - low)
                crowd = sum(max(0, min(high, b) - max(low, a)) / max(1, high - low) for a, b in stage.taken.values())
                return shared + 0.6 * crowd + 0.03 * abs(shift)
            who.moved = min((s for s in SHIFTS if s == 0 or part.low + s >= FLOOR and part.high + s <= CEILING), key=cost)
    stage.taken[who.slot] = (part.low + who.moved, part.high + who.moved)
    return who.moved


def rubs(pitch: int, keys: Sequence[int]) -> bool:
    """A semitone, or that and an octave, from a key he is holding: mud, whatever the chord."""
    return any(abs(pitch - k) in (1, 13) for k in keys)


def space(beats: Sequence[float], stage: "Stage", who: "Musician") -> set[float]:
    """The chords to leave out because he is playing himself. A piano already says what
    the harmony is: four to the bar becomes two and four, and then nothing for a while."""
    feel = stage.feel
    if feel.loudness is None or feel.silence >= 1.5:         # he is resting: the floor is theirs
        return set()
    if all(b % 1 < 0.01 for b in beats) and len(beats) >= stage.ctx.beats_per_bar:
        if feel.density < 3:
            return set()
        if feel.density > 8:
            return set(beats)
        return {b for b in beats if round(b) % 2 == 0}
    keep = max(1, round(len(beats) * min(1.0, max(0.3, 1.2 - feel.density / 10))))
    his = {round(q % stage.ctx.beats_per_bar, 2) for q in stage.plan.his_spots}
    order = sorted(beats, key=lambda b: (round(b * 2) / 2 % stage.ctx.beats_per_bar in his, who._dice.random()))
    return set(order[keep:])


def comp_after(cues: Sequence["Cue"], stage: "Stage", who: "Musician") -> list["Cue"]:
    if who.slot == "perc" or not cues:
        return list(cues)
    start, plan, bpb = fill_start(stage), stage.plan, stage.ctx.beats_per_bar
    if start is not None:
        cues = [c._replace(length=min(c.length, max(0.1, start - c.beat))) for c in cues if c.beat < start - 0.01]
    chords: dict[float, list] = {}
    for c in cues:
        chords.setdefault(c.beat, []).append(c)
    if stage.roomy and who.slot != "pad":
        for beat in space(list(chords), stage, who):
            del chords[beat]
    # Together with him now and then, not all the time.
    chance = min(0.7, 1.4 * (plan.busy - 0.5))
    if chance > 0:
        his = {round(q % bpb, 2) for q in plan.his_spots}
        for beat in sorted(chords, reverse=True):
            if len(chords) > 1 and round(beat * 2) / 2 % bpb in his and who._dice.random() < chance:
                del chords[beat]
    others = [c for slot, played in stage.played.items() if slot not in ("bass", "drums", "perc") for c in played]
    out = []
    for beat, notes in chords.items():
        taken = {c.pitch for c in others if abs(c.beat - beat) < 0.13}
        free = [c for c in notes if c.pitch not in taken]
        if len(free) < min(2, len(notes)):       # all of it is there already: an octave away it adds something
            mine = {c.pitch for c in notes}
            for c in (c for c in notes if c.pitch in taken):
                other = next((p for p in (c.pitch + 12, c.pitch - 12) if FLOOR <= p <= CEILING and p not in taken and p not in mine), None)
                if other is not None:
                    free.append(c._replace(pitch=other))
        out += free or notes
    return sorted(out, key=lambda c: c.beat)


def shifted(it, by: int):
    return replace(it, register=it.register + by) if by else it
