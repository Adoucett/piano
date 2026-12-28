"""Static voicing previews for the right-rail chord-diagram panel.

`GET /api/voicings/{chord_symbol}` returns every named voicing's MIDI
pitches so the frontend can render a stack of mini-keyboards. The
voicings themselves are computed by :mod:`backend.engine.voicings`; this
module just resolves the chord symbol, calls each voicing builder, and
attaches human-friendly labels + descriptions.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..analysis.changes import parse_chord_symbol
from ..engine.voicings import VOICING_STYLES, get_voicing


router = APIRouter()


_LABELS: dict[str, tuple[str, str]] = {
    "shell_2":    ("Shell (3 + b7)",            "Bud Powell minimalist LH"),
    "rootless_a": ("Rootless A (b3 5 b7 9)",    "Classic Bill Evans"),
    "rootless_b": ("Rootless B (b7 9 b3 5)",    "A's inversion - alternate per bar"),
    "drop_2":     ("Drop 2",                    "Richer, longer notes"),
    "quartal":    ("Quartal (1 4 b7)",          "McCoy Tyner stacked fourths"),
    "powell":     ("Powell (root oct + shell)", "Bebop LH octaves"),
}

# Order of voicings shown in the rail (matches the spec, NOT VOICING_STYLES'
# internal dispatch order so the cards land in a friendly progression).
_ORDER: list[str] = ["shell_2", "rootless_a", "rootless_b", "drop_2", "quartal", "powell"]


@router.get("/{chord_symbol}")
def voicings_for_chord(chord_symbol: str, target_low: int = 60) -> dict:
    chord = parse_chord_symbol(chord_symbol)
    if chord is None:
        raise HTTPException(status_code=422, detail=f"unparseable chord: {chord_symbol!r}")

    out_voicings: list[dict] = []
    for vid in _ORDER:
        if vid not in VOICING_STYLES:
            continue
        builder = get_voicing(vid)
        try:
            pitches = list(builder(chord, target_low))
        except Exception:
            pitches = []
        label, description = _LABELS.get(vid, (vid, ""))
        out_voicings.append({
            "id": vid,
            "label": label,
            "pitches": pitches,
            "description": description,
        })

    return {"chord": chord.display, "voicings": out_voicings}
