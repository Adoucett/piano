"""LessonEngine wrapper - single-user, in-process state."""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..core.lesson import LessonEngine


router = APIRouter()


class LoadRequest(BaseModel):
    packet: dict[str, Any] = Field(..., description="ChatMIDI packet")


class NoteRequest(BaseModel):
    pitch: int = Field(..., ge=0, le=127)


class PreviewRequest(BaseModel):
    count: int = Field(4, ge=1, le=32)
    velocity: int = Field(84, ge=1, le=127)


_engine = LessonEngine()


def _snapshot() -> dict[str, Any]:
    bar, beat = _engine.current_position()
    return {
        "active": _engine.active,
        "current_idx": _engine.current_idx,
        "total_steps": _engine.total_steps,
        "is_complete": _engine.is_complete,
        "hits": _engine.hits,
        "misses": _engine.misses,
        "streak": _engine.streak,
        "best_streak": _engine.best_streak,
        "expected_pitches": sorted(_engine.expected_pitches()),
        "held_correct": sorted(_engine.held_correct()),
        "current_bar": bar,
        "current_beat": beat,
        "current_time_ms": _engine.current_time_ms(),
    }


@router.post("/load")
async def load(req: LoadRequest) -> dict[str, Any]:
    _engine.load_packet(req.packet)
    return {
        **_snapshot(),
        "meta": _engine.packet_meta,
    }


@router.post("/note-on")
async def note_on(req: NoteRequest) -> dict[str, Any]:
    if not _engine.active:
        raise HTTPException(status_code=400, detail="No lesson loaded")
    result = _engine.on_note_on(req.pitch)
    return {
        "result": {
            "correct": result["correct"],
            "advanced": result["advanced"],
            "completed": result["completed"],
            "expected": sorted(result["expected"]),
            "held": sorted(result["held"]),
        },
        "state": _snapshot(),
    }


@router.post("/note-off")
async def note_off(req: NoteRequest) -> dict[str, Any]:
    _engine.on_note_off(req.pitch)
    return _snapshot()


@router.post("/skip")
async def skip() -> dict[str, Any]:
    _engine.skip_step()
    return _snapshot()


@router.post("/back")
async def back() -> dict[str, Any]:
    _engine.go_back()
    return _snapshot()


@router.post("/reset")
async def reset() -> dict[str, Any]:
    _engine.reset()
    return _snapshot()


@router.post("/stop")
async def stop() -> dict[str, Any]:
    _engine.stop()
    return _snapshot()


@router.get("/preview")
async def preview(count: int = 4) -> dict[str, Any]:
    steps = _engine.preview_steps(count)
    return {
        "count": len(steps),
        "steps": [
            {"t_ms": t, "pitches": sorted(pitches)}
            for t, pitches in steps
        ],
    }


@router.post("/play-preview")
async def play_preview(req: PreviewRequest, request: Request) -> dict[str, Any]:
    steps = _engine.preview_steps(req.count)
    if not steps:
        return {"count": 0, "steps": [], "has_midi_output": False}
    has_midi_output = bool(getattr(request.app.state.midi_router, "has_target", False))
    if has_midi_output:
        asyncio.create_task(_dispatch_preview(request.app, steps, req.velocity))
    return {
        "count": len(steps),
        "has_midi_output": has_midi_output,
        "steps": [
            {"t_ms": t, "pitches": sorted(pitches)}
            for t, pitches in steps
        ],
    }


@router.get("/state")
async def state() -> dict[str, Any]:
    return _snapshot()


async def _dispatch_preview(app, steps: list[tuple[int, set[int]]], velocity: int) -> None:
    router_out = app.state.midi_router
    hub = app.state.midi_hub
    t0 = steps[0][0]
    loop = asyncio.get_running_loop()
    start = loop.time() + 0.04
    for t_ms, pitches in steps:
        when = start + max(0, t_ms - t0) / 1000.0
        await asyncio.sleep(max(0.0, when - loop.time()))
        for pitch in sorted(pitches):
            router_out.note_on(pitch, velocity, channel=0)
            hub.publish({"kind": "note_on", "pitch": int(pitch), "velocity": int(velocity), "channel": 0})
        asyncio.create_task(_preview_note_off(router_out, hub, sorted(pitches), 0.42))


async def _preview_note_off(router_out, hub, pitches: list[int], delay_s: float) -> None:
    await asyncio.sleep(delay_s)
    for pitch in pitches:
        router_out.note_off(pitch, channel=0)
        hub.publish({"kind": "note_off", "pitch": int(pitch), "velocity": 0, "channel": 0})
