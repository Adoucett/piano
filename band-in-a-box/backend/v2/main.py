"""NordLM v2 FastAPI app.

Single-process, lightweight, vanilla static UI. No React, no Vite, no per-note
REST. The browser subscribes to engine snapshots over a WebSocket and only
issues high-level intent (select song, play, record, save).
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.analysis import repertoire as rep_mod
from .engine import V2Engine


HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"


class PlayRequest(BaseModel):
    bpm: int | None = Field(default=None, ge=40, le=260)
    feel: str | None = None
    voicing: str | None = None
    play_drums: bool | None = None
    play_bass: bool | None = None
    play_piano: bool | None = None


class SeekRequest(BaseModel):
    bar: int = Field(..., ge=1)


class SaveRequest(BaseModel):
    title: str = Field(..., min_length=1)


class LessonLoadRequest(BaseModel):
    piece_id: str
    bars: str | None = None  # e.g. "1-8"


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = V2Engine()
    await engine.start()
    app.state.engine = engine
    try:
        yield
    finally:
        await engine.stop()


app = FastAPI(title="NordLM v2", version="0.2.0", lifespan=lifespan)

if STATIC.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


@app.get("/healthz", include_in_schema=False)
async def healthz() -> dict[str, Any]:
    return {"status": "ok", "app": "nordlm-v2"}


@app.get("/", include_in_schema=False)
async def index():
    path = STATIC / "index.html"
    if path.exists():
        return FileResponse(str(path))
    return HTMLResponse("<h1>NordLM v2</h1>")


# ---------------- state / standards ----------------

@app.get("/api/v2/state")
async def state() -> dict[str, Any]:
    return app.state.engine.snapshot()


@app.get("/api/v2/standards")
async def standards() -> dict[str, Any]:
    rows = await app.state.engine.list_standards()
    return {"count": len(rows), "standards": rows}


@app.post("/api/v2/standards/{slug}/select")
async def select_standard(slug: str) -> dict[str, Any]:
    try:
        return await app.state.engine.select_standard(slug)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown standard: {slug}")


@app.post("/api/v2/play")
async def play(req: PlayRequest) -> dict[str, Any]:
    await app.state.engine.play_standard(
        bpm=req.bpm,
        feel=req.feel,
        voicing=req.voicing,
        play_drums=req.play_drums,
        play_bass=req.play_bass,
        play_piano=req.play_piano,
    )
    return app.state.engine.snapshot()


@app.post("/api/v2/stop")
async def stop() -> dict[str, Any]:
    await app.state.engine.stop_playback()
    return app.state.engine.snapshot()


@app.post("/api/v2/panic")
async def panic() -> dict[str, Any]:
    """Hard-stop everything. Sends all-notes-off / all-sound-off across
    every channel, cancels playback, stops recording. Idempotent."""
    await app.state.engine.panic()
    return app.state.engine.snapshot()


@app.post("/api/v2/seek")
async def seek(req: SeekRequest) -> dict[str, Any]:
    await app.state.engine.seek_bar(req.bar)
    return app.state.engine.snapshot()


# ---------------- voicings + coaching ----------------

@app.get("/api/v2/voicings/{chord_symbol:path}")
async def voicings(chord_symbol: str, target_low: int = 60) -> dict[str, Any]:
    return app.state.engine.voicings_for(chord_symbol, target_low=target_low)


@app.get("/api/v2/coach/{chord_symbol:path}")
async def coach(chord_symbol: str) -> dict[str, Any]:
    data = app.state.engine.coaching_for(chord_symbol)
    if not data:
        raise HTTPException(status_code=422, detail=f"unparseable chord: {chord_symbol!r}")
    return data


# ---------------- recording ----------------

@app.post("/api/v2/record/start")
async def record_start() -> dict[str, Any]:
    await app.state.engine.start_recording()
    return app.state.engine.snapshot()


@app.post("/api/v2/record/stop")
async def record_stop() -> dict[str, Any]:
    await app.state.engine.stop_recording()
    return app.state.engine.snapshot()


@app.post("/api/v2/record/play")
async def record_play() -> dict[str, Any]:
    await app.state.engine.play_recording()
    return app.state.engine.snapshot()


@app.post("/api/v2/record/clear")
async def record_clear() -> dict[str, Any]:
    app.state.engine.clear_recording()
    return app.state.engine.snapshot()


@app.get("/api/v2/record/chatmidi")
async def record_chatmidi() -> dict[str, Any]:
    return app.state.engine.chatmidi_packet()


@app.get("/api/v2/record/chatmidi.txt", response_class=PlainTextResponse)
async def record_chatmidi_text() -> PlainTextResponse:
    return PlainTextResponse(app.state.engine.chatmidi_text())


# ---------------- library ----------------

@app.get("/api/v2/library")
async def list_library() -> dict[str, Any]:
    rows = app.state.engine.list_library()
    return {"count": len(rows), "entries": rows}


@app.post("/api/v2/library/save")
async def save_library(req: SaveRequest) -> dict[str, Any]:
    return app.state.engine.save_library(req.title)


@app.post("/api/v2/library/{filename}/load")
async def load_library(filename: str) -> dict[str, Any]:
    pkt = app.state.engine.load_library(filename)
    if pkt is None:
        raise HTTPException(status_code=404, detail=filename)
    return {"filename": filename, "packet": pkt}


@app.delete("/api/v2/library/{filename}")
async def delete_library(filename: str) -> dict[str, Any]:
    if not app.state.engine.delete_library(filename):
        raise HTTPException(status_code=404, detail=filename)
    return {"deleted": filename}


# ---------------- repertoire (Bach / Mozart / Beethoven) ----------------

@app.get("/api/v2/repertoire")
async def list_repertoire() -> dict[str, Any]:
    entries = rep_mod.list_pieces()
    return {
        "count": len(entries),
        "pieces": [
            {
                "id": e.id,
                "title": e.title,
                "composer": e.composer,
                "catalog": e.catalog,
                "key": e.key,
                "set_name": e.set_name,
                "display": e.display,
                "cached": rep_mod.is_cached(e.id),
            }
            for e in entries
        ],
    }


@app.get("/api/v2/repertoire/{piece_id}/source.kern")
async def repertoire_kern(piece_id: str) -> Response:
    entry = rep_mod.get_piece(piece_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=piece_id)
    path = rep_mod.fetch_kern_path(piece_id)
    if not path:
        raise HTTPException(status_code=502, detail="Could not fetch kern")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    return Response(content=text, media_type="text/plain; charset=utf-8")


@app.post("/api/v2/lesson/load")
async def lesson_load(req: LessonLoadRequest) -> dict[str, Any]:
    entry = rep_mod.get_piece(req.piece_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=req.piece_id)
    bars = None
    if req.bars and "-" in req.bars:
        try:
            a, b = req.bars.split("-", 1)
            bars = (int(a), int(b))
        except ValueError:
            bars = None
    try:
        packet = rep_mod.load_chatmidi(req.piece_id, bars=bars)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not load piece: {exc}")
    title = f"{entry.composer} - {entry.title}"
    await app.state.engine.load_lesson_from_packet(packet, title)
    return app.state.engine.snapshot()


@app.post("/api/v2/lesson/reset")
async def lesson_reset() -> dict[str, Any]:
    await app.state.engine.lesson_reset()
    return app.state.engine.snapshot()


@app.post("/api/v2/lesson/skip")
async def lesson_skip() -> dict[str, Any]:
    await app.state.engine.lesson_skip()
    return app.state.engine.snapshot()


@app.post("/api/v2/lesson/back")
async def lesson_back() -> dict[str, Any]:
    await app.state.engine.lesson_back()
    return app.state.engine.snapshot()


@app.post("/api/v2/lesson/stop")
async def lesson_stop() -> dict[str, Any]:
    await app.state.engine.lesson_stop()
    return app.state.engine.snapshot()


# ---------------- websocket ----------------

@app.websocket("/ws/v2")
async def ws_v2(ws: WebSocket) -> None:
    await ws.accept()
    engine = app.state.engine
    q = engine.subscribe()
    try:
        await ws.send_json({"type": "state", "state": engine.snapshot()})
        while True:
            msg = await q.get()
            await ws.send_json(msg)
    except WebSocketDisconnect:
        pass
    finally:
        engine.unsubscribe(q)
        # If no UI is watching anymore, silence everything. Otherwise
        # closing the browser tab leaves the master clock + FluidSynth
        # voicing notes forever with no way to stop them.
        if not engine.subscribers:
            try:
                await engine.panic()
            except Exception:
                pass
