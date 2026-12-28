"""What each musician is up to, in words, bar by bar. Only for the page: it reads what
was decided and never changes a note."""
from __future__ import annotations

from typing import Any

from ..engine.musician import NEUTRAL

BASS = {"walk": "Walking", "broken": "Breaking up the time", "two": "Playing in two", "pedal": "Holding a pedal note",
        "groove": "Playing the groove", "none": "Laying out"}
DRUMS = {"brushes": "Light brushes", "ride": "Riding the cymbal", "hats": "On the hi-hats", "stir": "Stirring the brushes",
         "groove": "Playing the groove", "none": "Laying out"}
FREER = ("none", "pedal", "two", "groove", "broken", "walk")      # how much a bassist moves, least first
HIGH_BASS = 46                   # above here (as written) the bass is singing rather than supporting


def _mood(mood: float) -> str:
    return "on fire" if mood > 0.55 else "warming up" if mood > 0.2 else "holding back" if mood < -0.35 else ""


class Teller:
    """One for each tune: it remembers the bar before, to say what changed."""

    def __init__(self) -> None:
        self._was: dict[str, Any] = {}
        self._heat: float | None = None
        self._moved: dict[str, int] = {}         # where each chord player last was

    def people(self, band: Any, it: Any) -> dict[str, dict]:
        out = {}
        for m in band.musicians:
            mine = m.now or it
            material = m.memory[-1][1] if m.memory and m.memory[-1][0] == it.bar_idx else []
            does, why = getattr(self, f"_{m.kind}")(m, mine, it, material)
            self._was[m.slot] = mine
            who = m.personality
            out[m.slot] = {"does": does, "why": why, "level": round(mine.heat, 2), "notes": len(material),
                           "mood": "" if who == NEUTRAL else _mood(m.mood)}
        return out

    def band(self, it: Any) -> str:
        """Why the whole band is where it is."""
        f, was, self._heat = it.feel, self._heat, it.heat
        if it.ending:
            return "Taking it home."
        if f.loudness is None:
            return "You are resting, so the band is keeping it going by itself."
        move = 0 if was is None else it.heat - was
        way = "is building with you" if move > 0.03 else "is coming down with you" if move < -0.03 else "is with you"
        you = "Lots of notes from you" if f.density > 5 else "You are leaving space" if f.density < 1 else "You are playing"
        return f"{you}: the band {way}."

    # ----- one by one ------------------------------------------------------------------

    def _bass(self, m: Any, mine: Any, it: Any, notes: list) -> tuple[str, str]:
        if it.ending:
            return "Landing the ending", ""
        if it.solo:
            return "Laying out", "It is the drummer's solo"
        does, was = BASS.get(mine.bass, "Playing"), self._was.get("bass")
        why = []
        if notes and sorted(n[2] for n in notes)[len(notes) // 2] >= HIGH_BASS:
            does += ", up high"
        if was is not None and was.bass != mine.bass:
            more = FREER.index(mine.bass) - FREER.index(was.bass) if {mine.bass, was.bass} <= set(FREER) else 0
            why.append("opened up because there is more going on" if more > 0 else "simpler, to leave you room" if more < 0 else "changing the feel")
        if mine.alone:
            why.append("no drummer, so it carries the time")
        said = getattr(m, "saying", "")
        if said == "sing":
            does = "Singing"
            why.insert(0, "answering your phrase")
        elif said == "hold":
            why = ["one note under the changes"]
        elif it.motif:
            why.append("playing your idea back to you")
        elif mine.locks:
            why.append("landing with the kick drum")
        elif it.hits:
            why.append("catching your accents")
        elif not it.next_plays_bass:
            why.append("staying clear of your left hand")
        return does, _sentence(why)

    def _drums(self, m: Any, mine: Any, it: Any, strokes: list) -> tuple[str, str]:
        if it.ending:
            return "Landing the ending", ""
        if it.solo:
            bar, of = it.solo
            return f"Soloing, bar {bar + 1} of {of}", ""
        does, was = DRUMS.get(mine.drums, "Playing"), self._was.get("drums")
        why = []
        if mine.fill:
            does = "Big fill" if mine.fill == "section" and mine.fill_length > 1 else "Small fill"
            why.append("a new section is coming" if mine.fill == "section" else "the phrase is ending")
        elif was is not None and was.drums != mine.drums:
            why.append("moved up a gear" if mine.drums == "ride" else "came down a gear")
        if it.section_start and not mine.fill:
            why.append("marking the new section")
        said = getattr(m, "saying", "")
        if said:
            why.append({"echo": "picking up your rhythm", "over": "threes across the barline", "open": "breaking up the time"}[said])
        elif it.motif:
            why.append("playing your idea back to you")
        elif it.hits:
            why.append("catching your accents")
        elif mine.hits:
            why.append("kicking with the bass")
        return does, _sentence(why)

    def _part(self, m: Any, mine: Any, it: Any, cues: list) -> tuple[str, str]:
        if it.ending:
            return "Landing the ending", ""
        if it.solo:
            return "Laying out", "It is the drummer's solo"
        hits = len({round(c.beat, 2) for c in cues})
        if not hits:
            return "Laying out", "Leaving this bar to you"
        long = max(c.length for c in cues)
        beats = sorted({c.beat for c in cues})
        does = "Four to the bar" if beats == [0, 1, 2, 3] else "Holding a chord" if hits == 1 and long >= 2 else "One short stab" if hits == 1 else f"{hits} hits this bar"
        why = []
        moved, before = m.moved or 0, self._moved.get(m.slot, 0)
        self._moved[m.slot] = moved
        if moved != before:                      # once, when it happens
            why.append(f"moved {'up' if moved > before else 'down'}, out of the way of your hands" if moved else "back where it usually plays")
        if it.hits:
            why.append("catching your accents")
        return does, _sentence(why)


def _sentence(parts: list[str]) -> str:
    text = ", ".join(parts[:2])
    return text[:1].upper() + text[1:]


__all__ = ["Teller"]
