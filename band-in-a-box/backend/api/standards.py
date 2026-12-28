"""iRealPro standards catalog REST API."""
from __future__ import annotations

import re
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, UploadFile, File

from ..analysis import changes as changes_mod
from ..analysis import ireal
from ..analysis.sections import parse_irealpro_sections


router = APIRouter()


_CACHE: dict[str, Any] = {"by_slug": {}, "loaded": False, "list": []}


def _slugify(title: str) -> str:
    s = re.sub(r"[^\w\s-]", "", (title or "").strip().lower())
    s = re.sub(r"[-\s]+", "-", s).strip("-")
    return s or "untitled"


def _ensure_loaded() -> list[ireal.Standard]:
    """Lazy-load the iRealPro catalog. Falls back to auto-import from the
    bundled RTF the first time we run with an empty cache (or whenever the
    cache is from a pre-Phase-5 build that lacks ``chord_string``)."""
    if _CACHE["loaded"]:
        return _CACHE["list"]

    stds = ireal.load_catalog()
    if not stds or ireal.cache_is_stale(stds):
        try:
            refreshed = ireal.auto_import_if_available()
        except Exception:
            refreshed = None
        if refreshed:
            stds = refreshed

    _CACHE["list"] = stds
    _CACHE["by_slug"] = {}
    seen: dict[str, int] = {}
    for s in stds:
        base = _slugify(s.title)
        i = seen.get(base, 0)
        slug = base if i == 0 else f"{base}-{i + 1}"
        seen[base] = i + 1
        _CACHE["by_slug"][slug] = s
    _CACHE["loaded"] = True
    return stds


def _standard_to_dict(slug: str, s: ireal.Standard) -> dict[str, Any]:
    d = asdict(s)
    d["slug"] = slug
    d["progression"] = s.progression_text
    d["unique_chord_count"] = s.unique_chord_count
    # JSON cannot encode tuples directly - normalize to list
    d["time_signature"] = list(s.time_signature)
    # Make sure `measures` round-trips as a list-of-lists even for any
    # legacy Standard records that snuck through as list[str].
    norm: list[list[str]] = []
    for bar in s.measures or []:
        if isinstance(bar, list):
            norm.append([str(c) for c in bar if c])
        elif isinstance(bar, str) and bar:
            norm.append([bar])
    d["measures"] = norm
    return d


def _chord_to_dict(c: "changes_mod.ParsedChord") -> dict[str, Any]:
    return {
        "raw": c.raw,
        "root": c.root,
        "quality": c.quality,
        "bass": c.bass,
        "display": c.display,
    }


@router.get("")
async def list_standards() -> dict[str, Any]:
    stds = _ensure_loaded()
    out: list[dict[str, Any]] = []
    for slug, s in _CACHE["by_slug"].items():
        out.append({
            "slug": slug,
            "title": s.title,
            "composer": s.composer,
            "key": s.key,
            "style": s.style,
            "time_signature": list(s.time_signature),
            "chord_count": s.chord_count,
            "bpm": s.bpm,
        })
    return {"count": len(out), "standards": out}


@router.get("/{slug}")
async def get_standard(slug: str) -> dict[str, Any]:
    _ensure_loaded()
    s = _CACHE["by_slug"].get(slug)
    if s is None:
        raise HTTPException(status_code=404, detail=f"Unknown standard: {slug}")

    # Build per-bar parsed-chord lists from the v2 measures shape. Each
    # bar may contain 1-4 chords (e.g. mid-bar ii-V). ``parsed_chords``
    # stays as the FLATTENED list so existing flat-iteration callers keep
    # working; ``parsed_bars`` is the new shape the chord chart uses.
    parsed_bars: list[list[changes_mod.ParsedChord]] = []
    for bar in s.measures or []:
        bar_parsed: list[changes_mod.ParsedChord] = []
        for sym in (bar or []):
            pc = changes_mod.parse_chord_symbol(sym)
            if pc is not None:
                bar_parsed.append(pc)
        if bar_parsed:
            parsed_bars.append(bar_parsed)

    parsed_flat: list[changes_mod.ParsedChord] = [
        c for bar in parsed_bars for c in bar
    ]
    scale_map = changes_mod.scale_map(parsed_flat)

    sections: list[dict] = []
    if s.chord_string:
        try:
            sections = [m.to_dict() for m in parse_irealpro_sections(s.chord_string)]
        except Exception:
            sections = []

    return {
        **_standard_to_dict(slug, s),
        "scale_map": scale_map,
        "parsed_chords": [_chord_to_dict(c) for c in parsed_flat],
        "parsed_bars": [
            [_chord_to_dict(c) for c in bar] for bar in parsed_bars
        ],
        "sections": sections,
        "chord_string": s.chord_string,
    }


@router.post("/reimport")
async def reimport_standards(file: UploadFile | None = File(default=None)) -> dict[str, Any]:
    """Re-parse the iRealPro catalog. If a file is uploaded, parse that;
    otherwise re-parse the bundled RTF in `data/`."""
    if file is not None:
        data = await file.read()
        suffix = Path(file.filename or "ireal.rtf").suffix or ".rtf"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(data)
            tmp_path = Path(tmp.name)
        try:
            stds = ireal.import_from_path(tmp_path)
        finally:
            try:
                tmp_path.unlink()
            except OSError:
                pass
    else:
        # Re-read the bundled source.
        found: list[ireal.Standard] = []
        for src in ireal.known_source_locations():
            if src.exists():
                try:
                    if src.suffix.lower() == ".rtf":
                        found = ireal.parse_irealpro_rtf(src)
                    else:
                        found = ireal.import_from_path(src)
                    if found:
                        break
                except Exception:
                    continue
        stds = found

    if not stds:
        raise HTTPException(status_code=422, detail="No standards parsed from source")

    ireal.save_catalog(stds)
    _CACHE["loaded"] = False
    _ensure_loaded()
    return {"count": len(stds)}
