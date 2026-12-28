"""Coaching tips for jazz chords.

`GET /api/coaching/chord/{chord_symbol}` returns a small JSON dict with the
chord's guide tones, scale tones, color tones, recommended scale, alternative
scales, and a one-line coaching tip + common substitution. Static lookup
keyed on the chord's coarse kind (maj/min/dom/m7b5/dim7/sus/aug).

The tips are written for a working jazz pianist - assume the player knows
their modes but wants a quick reminder of WHY this scale fits this chord.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..analysis import scales as scales_mod
from ..analysis.changes import parse_chord_symbol, scale_for_chord
from ..engine.style_base import ChordKind, classify


router = APIRouter()


# ---------------------------------------------------------------------------
# Static lookup keyed on ChordKind.
# ---------------------------------------------------------------------------

# Intervals (semitones above the chord root) that count as the chord's
# guide tones (3rd + 7th, or kind-equivalent). Used to thicken those scale
# chips in the SoloHelper UI.
_GUIDE_TONES: dict[ChordKind, list[int]] = {
    "maj":  [4, 11],   # 3 + 7
    "min":  [3, 10],   # b3 + b7
    "dom":  [4, 10],   # 3 + b7
    "m7b5": [3, 10],   # b3 + b7
    "dim7": [3, 9],    # b3 + bb7
    "sus":  [5, 10],   # 4 + b7
    "aug":  [4, 10],   # 3 + b7
}

# "Color tone" intervals: extensions / tensions the player should lean on
# for the chord-kind's signature flavor.
_COLOR_TONES: dict[ChordKind, list[int]] = {
    "maj":  [2, 6],    # 9 + #11 (Lydian color)
    "min":  [2, 9],    # 9 + 13 (Dorian's 9 and natural 6)
    "dom":  [2, 9],    # 9 + 13 (Mixolydian)
    "m7b5": [2],       # 9 (Locrian #2 raises 2)
    "dim7": [2],       # 9 ("symmetric" diminished, lean on 9 + b13)
    "sus":  [2],       # 9
    "aug":  [2],       # 9 / whole-tone color
}

_TIPS: dict[ChordKind, str] = {
    "maj":  "Use the 9 and #11 to brighten. Avoid the natural 4 — it clashes with the major 3rd.",
    "min":  "Dorian = m7 with a NATURAL 6. The 6 is your color note — lean on it to avoid sounding like default minor.",
    "dom":  "Guide tones are the 3rd and b7th. Add 9, 13 for Mixolydian; b9, #9, #11, b13 for altered tension.",
    "m7b5": "Locrian is the textbook half-diminished scale. For modern flavor, try Locrian #2 (mode VI of melodic minor) — keeps the b5 but raises the 2nd.",
    "dim7": "Whole-Half diminished. The chord is symmetrical, so the same shape works from 4 different roots a minor 3rd apart.",
    "sus":  "Plays the dominant function without committing to major or minor. 4 and 5 are the body; b7 adds motion.",
    "aug":  "Whole tone or altered. Resolves up OR down by a half-step.",
}

_SUBSTITUTIONS: dict[ChordKind, str] = {
    "maj":  "I-VI-II-V around it; or the parallel minor's bVII for a modal interchange color.",
    "min":  "bIIIm7 (same family); or bring in the IV7 for Dorian → Mixolydian motion.",
    "dom":  "tritone sub (a half-step down with a b5/#11 flavor); or the V/V approach a fifth above.",
    "m7b5": "use it as the iim7b5 of a minor ii-V-i; tritone sub on the following V7b9 works beautifully.",
    "dim7": "any of the 4 roots a m3rd apart; or sub for a dominant 7b9 a half-step below.",
    "sus":  "use as V7sus before resolving to I; the bVIImaj7 also fits a sus mood.",
    "aug":  "whole-tone shape lets you sub for a V7+5; resolve a half-step in either direction.",
}


@router.get("/chord/{chord_symbol}")
def coach_chord(chord_symbol: str) -> dict:
    """Return the coaching dict for ``chord_symbol`` (e.g. "Cm7", "F7b9")."""
    chord = parse_chord_symbol(chord_symbol)
    if chord is None:
        raise HTTPException(status_code=422, detail=f"unparseable chord: {chord_symbol!r}")
    kind = classify(chord)
    scale_root, scale_name, alternatives = scale_for_chord(chord)

    root_pc = scales_mod.root_to_pc(chord.root)
    spell_root = chord.root
    if root_pc is None:
        raise HTTPException(status_code=422, detail=f"unparseable root: {chord.root!r}")

    def spell(pc: int) -> str:
        return scales_mod.pc_to_name(pc % 12, root_for_spelling=spell_root)

    guide_tones = [spell(root_pc + i) for i in _GUIDE_TONES.get(kind, [])]
    color_tones = [spell(root_pc + i) for i in _COLOR_TONES.get(kind, [])]
    scale_tones = scales_mod.scale_note_names(scale_root, scale_name)

    return {
        "chord": chord.display,
        "kind": kind,
        "root": chord.root,
        "scale": f"{scale_root} {scale_name}",
        "scale_root": scale_root,
        "scale_name": scale_name,
        "guide_tones": guide_tones,
        "color_tones": color_tones,
        "scale_tones": scale_tones,
        "alternatives": list(alternatives),
        "tip": _TIPS.get(kind, ""),
        "common_substitution": _SUBSTITUTIONS.get(kind, ""),
    }
