"""Stateless music-theory endpoints."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..analysis import chord_detector
from ..analysis import changes as changes_mod


router = APIRouter()


class ChordDetectRequest(BaseModel):
    pitches: list[int] = Field(..., description="MIDI pitches 0-127")


class ScaleForChordRequest(BaseModel):
    chord: str = Field(..., description="Chord symbol, e.g. 'Cm7' or 'F7b9'")


class ParseProgressionRequest(BaseModel):
    text: str = Field(..., description="Pipe/comma/space-separated chord progression")


@router.post("/chord-detect")
async def chord_detect(req: ChordDetectRequest) -> dict[str, Any]:
    try:
        symbol, bass = chord_detector.detect_chord(list(req.pitches))
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"detect_chord failed: {exc}")
    return {"symbol": symbol, "bass": bass}


@router.post("/scale-for-chord")
async def scale_for_chord(req: ScaleForChordRequest) -> dict[str, Any]:
    parsed = changes_mod.parse_chord_symbol(req.chord)
    if parsed is None:
        raise HTTPException(status_code=422, detail=f"Could not parse chord: {req.chord!r}")
    root, scale, alts = changes_mod.scale_for_chord(parsed)
    return {
        "chord": parsed.display,
        "root": root,
        "scale": scale,
        "alternatives": list(alts),
    }


@router.post("/parse-progression")
async def parse_progression(req: ParseProgressionRequest) -> dict[str, Any]:
    chords = changes_mod.parse_progression(req.text)
    out: list[dict[str, Any]] = []
    for ch in chords:
        root, scale, alts = changes_mod.scale_for_chord(ch)
        out.append({
            "chord": ch.display,
            "root": ch.root,
            "quality": ch.quality,
            "bass": ch.bass,
            "scale": f"{root} {scale}",
            "scale_root": root,
            "scale_name": scale,
            "alternatives": list(alts),
        })
    return {"count": len(out), "chords": out}
