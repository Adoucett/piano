"""Saved-recordings REST API."""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..core import library as library_mod


router = APIRouter()


class SaveRequest(BaseModel):
    title: str = Field(..., min_length=1)
    packet: dict[str, Any] = Field(...)


def _entry_to_dict(e: library_mod.LibraryEntry) -> dict[str, Any]:
    d = asdict(e)
    d["path"] = str(e.path)
    d["display"] = e.display
    return d


@router.get("")
async def list_library() -> dict[str, Any]:
    entries = library_mod.list_recordings()
    return {
        "count": len(entries),
        "entries": [_entry_to_dict(e) for e in entries],
    }


@router.post("")
async def save(req: SaveRequest) -> dict[str, Any]:
    entry = library_mod.save_recording(req.title, req.packet)
    return _entry_to_dict(entry)


@router.get("/{filename}")
async def load(filename: str) -> dict[str, Any]:
    packet = library_mod.load_recording(filename)
    if packet is None:
        raise HTTPException(status_code=404, detail=f"Not found: {filename}")
    return {"filename": filename, "packet": packet}


@router.delete("/{filename}")
async def delete(filename: str) -> dict[str, Any]:
    ok = library_mod.delete_recording(filename)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Not found: {filename}")
    return {"deleted": filename}
