"""FastAPI application: REST + WebSocket on http://127.0.0.1:8000.

Layout:
    /                       -> serves frontend/dist/index.html (placeholder for now)
    /assets/...             -> static mount onto frontend/dist/assets
    /ws/midi                -> bidirectional MIDI WebSocket
    /api/standards          -> iRealPro catalog
    /api/repertoire         -> classical pieces (Bach/Mozart/Beethoven kern)
    /api/analysis/...       -> stateless music-theory helpers
    /api/playback/...       -> backing-band transport (stubs for Phase 4)
    /api/lesson/...         -> LessonEngine wrapper
    /api/library/...        -> saved ChatMIDI recordings
    /api/config             -> read/write user prefs

On startup we open the Nord MIDI input port (auto-detected by name) and start
streaming its events into an asyncio.Queue that the WebSocket handler drains.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from .api import (
    analysis as analysis_api,
    coaching as coaching_api,
    config as config_api,
    lesson as lesson_api,
    library as library_api,
    midi_ports as midi_ports_api,
    midi_ws,
    playback as playback_api,
    repertoire as repertoire_api,
    standards as standards_api,
    voicings_preview as voicings_preview_api,
)
from .midi.input_listener import MidiInputListener
from .midi.output_router import MidiOutputRouter
from .midi.ports import find_nord_input, find_nord_output


log = logging.getLogger("nordlm.backend")


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_HERE = Path(__file__).resolve().parent
_PROJECT_ROOT = _HERE.parent
_FRONTEND_DIST = _PROJECT_ROOT / "frontend" / "dist"
_FRONTEND_ASSETS = _FRONTEND_DIST / "assets"


# ---------------------------------------------------------------------------
# Lifespan: open the Nord MIDI ports on startup, close them on shutdown.
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    loop = asyncio.get_running_loop()

    # Per-app shared queue for incoming MIDI events. The WebSocket handler
    # subscribes additional per-connection queues via a small fan-out hub.
    incoming_queue: asyncio.Queue = asyncio.Queue()
    hub = MidiHub(incoming_queue)

    listener = MidiInputListener()
    router = MidiOutputRouter()

    try:
        in_port = find_nord_input()
    except Exception as exc:
        log.warning("MIDI input enumeration failed: %s", exc)
        in_port = None
    try:
        out_port = find_nord_output()
    except Exception as exc:
        log.warning("MIDI output enumeration failed: %s", exc)
        out_port = None

    if in_port is not None:
        try:
            ok = await listener.start(loop, incoming_queue, port_name=in_port)
        except Exception as exc:
            log.warning("MIDI input open failed: %s", exc)
            ok = False
        log.info("MIDI input %s: %s", in_port, "open" if ok else f"FAILED ({listener.last_error})")
    else:
        log.info("MIDI input: no port available")

    if out_port is not None:
        try:
            router.set_port(out_port)
            log.info("MIDI output %s: open", out_port)
        except Exception as exc:
            log.warning("MIDI output failed: %s", exc)

    # Spawn the fan-out task that mirrors the central queue onto each
    # subscriber queue (one per WebSocket).
    fanout_task = asyncio.create_task(hub.run())

    app.state.midi_listener = listener
    app.state.midi_router = router
    app.state.midi_hub = hub
    app.state.midi_incoming = incoming_queue

    try:
        yield
    finally:
        # Stop the backing band first so it stops emitting note_offs.
        from .api import playback as _playback_api
        try:
            await _playback_api.shutdown()
        except Exception as exc:
            log.debug("playback shutdown raised %s (ignored)", exc)
        fanout_task.cancel()
        try:
            await fanout_task
        except (asyncio.CancelledError, Exception):
            pass
        await listener.stop()
        try:
            router.close()
        except Exception:
            pass


class MidiHub:
    """Tiny fan-out hub: one upstream queue, many downstream subscribers.

    The MidiInputListener pushes onto `upstream`; this task pulls each event
    and copies it onto every currently-subscribed downstream queue.
    """

    def __init__(self, upstream: asyncio.Queue) -> None:
        self._upstream = upstream
        self._subscribers: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=2048)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    def publish(self, event: dict) -> None:
        """Inject an event onto every subscriber queue without touching the
        upstream pipe. Used by the playback master clock to broadcast
        ``bar_start`` notifications to every connected WebSocket.
        """
        for q in list(self._subscribers):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                try:
                    q.get_nowait()
                    q.put_nowait(event)
                except Exception:
                    pass

    async def run(self) -> None:
        while True:
            ev = await self._upstream.get()
            # Snapshot subscribers - a websocket might disconnect mid-loop.
            for q in list(self._subscribers):
                try:
                    q.put_nowait(ev)
                except asyncio.QueueFull:
                    # Drop the oldest event so the queue can accept the new
                    # one; a slow client should never block real-time input.
                    try:
                        q.get_nowait()
                        q.put_nowait(ev)
                    except Exception:
                        pass


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(title="NordLM backend", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# API routers
# ---------------------------------------------------------------------------

app.include_router(standards_api.router, prefix="/api/standards", tags=["standards"])
app.include_router(repertoire_api.router, prefix="/api/repertoire", tags=["repertoire"])
app.include_router(analysis_api.router, prefix="/api/analysis", tags=["analysis"])
app.include_router(playback_api.router, prefix="/api/playback", tags=["playback"])
app.include_router(lesson_api.router, prefix="/api/lesson", tags=["lesson"])
app.include_router(library_api.router, prefix="/api/library", tags=["library"])
app.include_router(config_api.router, prefix="/api/config", tags=["config"])
app.include_router(midi_ports_api.router, prefix="/api/midi", tags=["midi"])
app.include_router(coaching_api.router, prefix="/api/coaching", tags=["coaching"])
app.include_router(voicings_preview_api.router, prefix="/api/voicings", tags=["voicings"])
app.include_router(midi_ws.router, tags=["midi"])


# ---------------------------------------------------------------------------
# Static + index
# ---------------------------------------------------------------------------

if _FRONTEND_ASSETS.exists():
    app.mount("/assets", StaticFiles(directory=str(_FRONTEND_ASSETS)), name="assets")


@app.get("/healthz", include_in_schema=False)
async def healthz() -> dict:
    """Liveness probe used by the Electron shell to know when the backend is
    ready to accept the first browser-window load. Cheap and side-effect-free.
    """
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def root() -> HTMLResponse:
    index_path = _FRONTEND_DIST / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))  # type: ignore[return-value]
    # Placeholder until Phase 2 builds the frontend.
    return HTMLResponse(
        "<!doctype html>\n"
        "<html><head><meta charset='utf-8'><title>NordLM backend</title></head>\n"
        "<body style='font-family:system-ui;background:#111;color:#eee;padding:24px'>\n"
        "<h1>NordLM backend is running</h1>\n"
        "<p>The frontend bundle has not been built yet "
        "(<code>frontend/dist/index.html</code> is missing).</p>\n"
        "<p>API: <a style='color:#5bf' href='/docs'>/docs</a></p>\n"
        "</body></html>\n",
        status_code=200,
    )
