"""Classical-repertoire REST API (Bach inventions, WTC, Mozart, Beethoven)."""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from ..analysis import repertoire


router = APIRouter()


def _parse_bars(bars: str | None) -> tuple[int, int] | None:
    if not bars:
        return None
    if "-" not in bars:
        try:
            n = int(bars.strip())
            return (n, n)
        except ValueError:
            return None
    try:
        a, b = bars.split("-", 1)
        return (int(a.strip()), int(b.strip()))
    except (ValueError, AttributeError):
        return None


def _entry_to_dict(e: repertoire.RepertoireEntry) -> dict[str, Any]:
    d = asdict(e)
    d["id"] = e.id
    d["display"] = e.display
    d["cached"] = repertoire.is_cached(e.id)
    return d


@router.get("")
async def list_repertoire() -> dict[str, Any]:
    entries = repertoire.list_pieces()
    return {
        "count": len(entries),
        "pieces": [_entry_to_dict(e) for e in entries],
    }


@router.get("/{piece_id}")
async def get_piece(
    piece_id: str,
    bars: str | None = Query(default=None, description="Inclusive 1-indexed range, e.g. '1-4'"),
) -> dict[str, Any]:
    entry = repertoire.get_piece(piece_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"Unknown piece: {piece_id}")
    bar_range = _parse_bars(bars)
    try:
        packet = repertoire.load_chatmidi(piece_id, bars=bar_range)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown piece: {piece_id}")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not load piece: {exc}")
    return {
        "piece": _entry_to_dict(entry),
        "bars": list(bar_range) if bar_range else None,
        "packet": packet,
    }


@router.get("/{piece_id}/source.kern")
async def get_kern(piece_id: str) -> Response:
    """Return the raw cached kern text. The frontend renders it natively
    with verovio.js (which gives us `getElementsAtTime` + xml:ids for live
    note highlighting). Falls back to a fetch if the cache is empty."""
    entry = repertoire.get_piece(piece_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"Unknown piece: {piece_id}")

    path = repertoire.fetch_kern_path(piece_id)
    if not path:
        raise HTTPException(status_code=502, detail="Could not fetch kern file")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Could not read kern: {exc}")
    return Response(content=text, media_type="text/plain; charset=utf-8")


@router.get("/{piece_id}/score.svg")
async def get_score_svg(
    piece_id: str,
    bars: str | None = Query(default=None),
) -> Response:
    """Render the kern file to SVG via verovio (Python binding). Useful as a
    fallback - the frontend renders the score natively with verovio.js."""
    entry = repertoire.get_piece(piece_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"Unknown piece: {piece_id}")

    path = repertoire.fetch_kern_path(piece_id)
    if not path:
        raise HTTPException(status_code=502, detail="Could not fetch kern file")

    try:
        import verovio  # type: ignore
    except ImportError:
        raise HTTPException(status_code=501, detail="verovio Python binding not installed")

    try:
        tk = verovio.toolkit()
        tk.setOptions({
            "pageWidth": 2100,
            "scale": 40,
            "adjustPageHeight": True,
            "footer": "none",
            "header": "none",
        })
        tk.loadFile(path)
        bar_range = _parse_bars(bars)
        if bar_range is not None:
            try:
                tk.select({"measureRange": f"{bar_range[0]}-{bar_range[1]}"})
            except Exception:
                pass
        svg = tk.renderToSVG(1)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"verovio render failed: {exc}")

    return Response(content=svg, media_type="image/svg+xml")
