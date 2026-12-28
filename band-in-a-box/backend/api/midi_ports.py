"""GET /api/midi/ports — list available MIDI inputs / outputs."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..midi import ports as midi_ports

router = APIRouter()


@router.get("/ports")
async def list_ports() -> dict[str, Any]:
    return {
        "inputs": midi_ports.list_inputs(),
        "outputs": midi_ports.list_outputs(),
    }
