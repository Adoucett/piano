"""Read / update persisted user preferences."""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from ..core.config import Config


router = APIRouter()


class ConfigUpdate(BaseModel):
    midi_in_port: str | None = None
    midi_out_port: str | None = None
    soundfont_path: str | None = None
    last_bpm: int | None = None
    last_quant: str | None = None
    last_time_signature: str | None = None
    transpose_semitones: int | None = None
    click_sound: str | None = None
    click_volume: int | None = None
    prompt_preamble: str | None = None
    saved_preambles: dict[str, str] | None = None


@router.get("")
async def get_config() -> dict[str, Any]:
    cfg = Config.load()
    return asdict(cfg)


@router.put("")
async def put_config(update: ConfigUpdate) -> dict[str, Any]:
    cfg = Config.load()
    for k, v in update.model_dump(exclude_unset=True).items():
        if hasattr(cfg, k) and v is not None:
            setattr(cfg, k, v)
    cfg.save()
    return asdict(cfg)
