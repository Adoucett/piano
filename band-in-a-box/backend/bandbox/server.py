"""The app's own small server: pages, library, imports, and one live connection.

It only answers this computer, and only its own page: any web page open in a
browser can send requests to localhost, so where a request comes from is checked.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import shutil
import sys
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .rig import PORTS, RIG
from ..analysis import ireal
from ..engine.genres import GENRES
from ..engine.musician import PERSONALITIES, TRIOS
from . import playlists, songs
from .arrange import CYCLES
from .sounds import KITS, SOUNDS
from .studio import CHOICES, RANGES, Studio

log = logging.getLogger(__name__)
HERE = Path(__file__).resolve().parent
LOCAL = ("127.0.0.1", "localhost")
MAX_UPLOAD = 200 * 2**20


def _is_ours(headers) -> bool:
    host = (headers.get("host") or "").rsplit(":", 1)
    if host[0] not in LOCAL:
        return False
    origin = headers.get("origin")
    return origin is None or urlparse(origin).netloc == headers.get("host")


# The house drummer improvises; this is where the time sits.
_SWING = {"kick": "x...........", "hat": "x..x.xx..x.x", "snare": "...x.....x.."}
_ROW = {"kick": 0, "snare": 1, "rim": 1, "clap": 1}


def _drum_steps(g) -> dict:
    """One bar of the style's drums, for the picture on its tile:
    steps in the bar, and which of them the low, middle and high drums play."""
    lines = g.drums.patterns[0] if g.drums else _SWING
    rows, size = [set(), set(), set()], 16
    for key, text in lines.items():
        bar = re.sub(r"\s", "", text).split("|")[0]
        size = len(bar)
        rows[_ROW.get(key, 2)] |= {i for i, c in enumerate(bar) if c not in ".-"}
    return {"steps": size, "rows": [sorted(r) for r in rows]}


def make_app(studio: Studio) -> FastAPI:
    jobs: dict[str, asyncio.Task] = {}
    version = hashlib.sha1(b"".join(p.read_bytes() for p in sorted((HERE / "static").glob("*.*")))).hexdigest()[:12]

    @asynccontextmanager
    async def life(_: FastAPI):
        await studio.open()
        yield
        for t in jobs.values():
            t.cancel()
        await asyncio.gather(*jobs.values(), return_exceptions=True)
        await studio.close()

    app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def only_us(request: Request, call_next):
        if not _is_ours(request.headers):
            return JSONResponse({"detail": "not from here"}, 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.exception_handler(songs.SongError)
    async def bad_song(_: Request, exc: songs.SongError):
        return JSONResponse({"detail": str(exc)}, 400)

    # ----- the library -------------------------------------------------------------------

    @app.get("/api/library")
    def library() -> dict:
        return {
            "songbook": studio.library.index(),
            "progressions": [{k: s[k] for k in ("id", "title", "composer", "style", "genre", "degrees", "bars", "minor")} for s in songs.progressions()],
            "mine": _mine(), "favourites": studio.settings.get("favourites", []), "recent": studio.settings.get("recent", []),
            "genres": [{"id": g.id, "name": g.name, "family": g.family, "about": g.about, "bpm": g.bpm, "colour": g.colour, "drums": _drum_steps(g), "low": g.low, "high": g.high,
                        "parts": ["Bass", "Drums", *(p.name for p in g.parts)]} for g in GENRES.values()],
            "for_style": songs.FOR_STYLE, "ranges": RANGES, "choices": CHOICES, "cycles": list(CYCLES), "sounds": SOUNDS, "kits": KITS,
            "players": {kind: [{"id": k, "name": p.name, "about": p.about} for k, p in all_.items()] for kind, all_ in PERSONALITIES.items()},
            "trios": [{"id": k, "name": t.name, "about": t.about, "bass": t.bass, "drums": t.drums} for k, t in TRIOS.items()],
        }

    def _mine() -> list[dict]:
        return [{k: s.get(k) for k in ("id", "title", "composer", "key", "minor", "genre", "bpm", "meter", "source")} | {"bars": len(s["bars"])}
                for s in studio.library.mine()]

    def _tell_mine() -> None:
        studio.tell({"type": "mine", "songs": _mine()})

    @app.get("/api/songs/{song_id}")
    def song(song_id: str) -> dict:
        s = studio.library.get(song_id)
        return s | {"text": songs.to_text(s)}

    @app.post("/api/songs")
    async def save(request: Request) -> dict:
        given = await request.json()
        if not isinstance(given, dict):
            raise songs.SongError("That is not a song.")
        if isinstance(given.get("text"), str):
            given["bars"], given["marks"] = songs.parse_text(given.pop("text"), int(given.get("meter") or 4))
        saved = studio.library.save(given)
        studio.song_saved(saved)
        _tell_mine()
        return saved

    @app.post("/api/check")
    async def check(request: Request) -> dict:
        given = await request.json()
        bars, marks = songs.parse_text(str(given.get("text", "")), int(given.get("meter") or 4))
        key, minor = songs.guess_key(bars)
        return {"bars": bars, "marks": marks, "key": key, "minor": minor}

    @app.delete("/api/songs/{song_id}")
    def remove(song_id: str) -> dict:
        studio.library.remove(song_id)
        _tell_mine()
        return {"removed": song_id}

    # ----- adding songs -------------------------------------------------------------------

    @app.post("/api/add")
    async def add(request: Request) -> dict:
        """Anything pasted: a link to a recording, an iReal link, or typed chords."""
        text = str((await request.json()).get("text", "")).strip()
        if text.startswith(("irealb://", "irealbook://")):
            made = []
            tunes, failed = playlists.read(text) if text.startswith("irealb://") else (ireal.parse_irealpro_url(text), [])
            for t in tunes[:2000]:
                made.append(studio.library.save(songs.from_standard(t, "") | {"id": "", "source": {"kind": "ireal"}}))
            if not made:
                raise songs.SongError("There are no songs in that iReal link.")
            _tell_mine()
            failed += [t.title for t in tunes[2000:]]
            return {"kind": "saved", "songs": [s["id"] for s in made], "failed": failed}
        if text.lower().startswith(("http://", "https://", "www.", "youtube.com", "youtu.be")):
            url = text.split()[0]
            url = url if "://" in url else "https://" + url
            if urlparse(url).hostname in (None, *LOCAL) and not studio.settings.get("test_links"):
                raise songs.SongError("That is not a link to a recording.")
            return {"kind": "listening", "job": _listen(url)}
        bars, marks = songs.parse_text(text)
        key, minor = songs.guess_key(bars)
        return {"kind": "chords", "bars": bars, "marks": marks, "key": key, "minor": minor}

    @app.post("/api/add/file")
    async def add_file(file: UploadFile) -> dict:
        folder = Path(tempfile.mkdtemp(prefix="bandbox-"))
        path = folder / ("recording" + Path(file.filename or "").suffix[:8])
        size = 0
        with path.open("wb") as out:
            while chunk := await file.read(2**20):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    shutil.rmtree(folder, ignore_errors=True)
                    raise HTTPException(413, "That file is over 200 MB.")
                out.write(chunk)
        return {"kind": "listening", "job": _listen(str(path), Path(file.filename or "Recording").stem, folder)}

    @app.delete("/api/add/{job}")
    async def stop_listening(job: str) -> dict:
        if job in jobs:
            jobs[job].cancel()
        return {"stopped": job}

    def _listen(source: str, title: str = "", folder: Path | None = None) -> str:
        job = uuid.uuid4().hex[:10]
        jobs[job] = asyncio.create_task(_run_listener(job, source, title, folder))
        jobs[job].add_done_callback(lambda _: jobs.pop(job, None))
        return job

    async def _run_listener(job: str, source: str, title: str, folder: Path | None) -> None:
        """Listen in another process: it is a minute of heavy sums."""
        tell = lambda **k: studio.tell({"type": "listening", "job": job, **k})
        p = None
        try:
            p = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "backend.bandbox.listen", source, "--title", title, cwd=songs.ROOT, limit=2**24,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            done = False
            async for line in p.stdout:
                got = json.loads(line)
                if "heard" in got:
                    tell(step="done", song=_from_recording(got["heard"]))
                    done = True
                elif "problem" in got:
                    tell(step="failed", text=got["problem"])
                    done = True
                else:
                    tell(**got)
            await p.wait()
            if not done:
                tell(step="failed", text="Listening stopped before it was finished.")
        except asyncio.CancelledError:
            tell(step="stopped")
            raise
        except Exception as exc:  # noqa: BLE001
            log.exception("listening to %s", source)
            tell(step="failed", text=f"That did not work: {exc}")
        finally:
            if p is not None and p.returncode is None:
                p.terminate()
            if folder is not None:
                shutil.rmtree(folder, ignore_errors=True)

    @app.post("/api/study")
    async def study(request: Request) -> dict:
        """Learn how a bass player goes about it, from links he chose. Keeps numbers, never sound."""
        c = await request.json()
        links = [u if "://" in u else "https://" + u for u in str(c.get("links", "")).split()][:12]
        if not links or any(urlparse(u).scheme not in ("http", "https") or urlparse(u).hostname in (None, *(() if studio.settings.get("test_links") else LOCAL)) for u in links):
            raise songs.SongError("Paste one or more links to recordings, one on each line.")
        if c.get("base", "mehldau") not in TRIOS:
            raise songs.SongError("There is no such trio to start from.")
        if "study" in jobs:
            raise songs.SongError("One set of records at a time, please.")
        jobs["study"] = asyncio.create_task(_study(links, str(c.get("base", "mehldau")), str(c.get("name", ""))[:40]))
        jobs["study"].add_done_callback(lambda _: jobs.pop("study", None))
        return {"kind": "studying", "of": len(links)}

    async def _study(links: list[str], base: str, name: str) -> None:
        tell, p, done = (lambda **k: studio.tell({"type": "studying", **k})), None, False
        try:
            p = await asyncio.create_subprocess_exec(
                "nice", sys.executable, "-m", "backend.bandbox.study", f"--base={base}", f"--name={name}", "--", *links, cwd=songs.ROOT, limit=2**24,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            async for line in p.stdout:
                got = json.loads(line)
                if "learned" in got:
                    trio = got["learned"]
                    failed = trio.pop("failed", [])
                    tell(step="done", id=studio.learn(trio), name=trio["name"], about=trio["about"], failed=failed)
                    done = True
                elif "problem" in got:
                    tell(step="failed", text=got["problem"])
                    done = True
                else:
                    tell(**got)
            if not done:
                tell(step="failed", text="It stopped before it was finished.")
        except Exception as exc:  # noqa: BLE001
            log.exception("studying")
            tell(step="failed", text=f"That did not work: {exc}")
        finally:
            if p is not None and p.returncode is None:
                p.terminate()

    def _from_recording(heard: dict) -> dict:
        """Save what was heard, and with it the songbook's own chart if it has the tune."""
        song = studio.library.save({k: heard[k] for k in ("title", "composer", "bars", "marks", "key", "minor", "bpm", "meter", "bar_times", "source")}
                                   | {"style": "From a recording", "genre": heard.get("genre")})
        out = {"id": song["id"], "title": song["title"], "sure": heard.get("sure"), "key": song["key"], "minor": song["minor"], "bpm": song["bpm"]}
        known = studio.library.match(heard["title"])
        if known:
            chart = studio.library.save(known | {"id": "", "title": f"{known['title']} (songbook chart)", "bpm": song["bpm"],
                                                 "source": song["source"] | {"chart": "songbook"}})
            # The recording may be in another key: move the chart there.
            if known.get("minor") == song["minor"] and known["key"] != song["key"]:
                studio.settings.setdefault("songs", {})[chart["id"]] = {
                    "genre": chart["genre"], "bpm": chart["bpm"], "shift": (songs.pc(song["key"]) - songs.pc(known["key"]) + 5) % 12 - 5}
            out["songbook"] = {"id": chart["id"], "title": known["title"]}
        _tell_mine()
        return out

    # ----- the live connection ---------------------------------------------------------------

    @app.get("/api/rig")
    def rig() -> list[dict]:
        return [{"id": k, "name": i.name, "port": PORTS[i.channel // 16], "channel": i.channel % 16 + 1, "patch": i.patch, "on": k in studio.rig}
                for k, i in RIG.items()]

    @app.websocket("/ws")
    async def live(ws: WebSocket) -> None:
        if not _is_ours(ws.headers):
            await ws.close(1008)
            return
        await ws.accept()
        out: asyncio.Queue = asyncio.Queue(maxsize=2000)

        def listener(message: dict) -> None:
            if out.full():                           # a window that has gone to sleep
                out.get_nowait()
            out.put_nowait(message)

        async def send() -> None:
            while True:
                await ws.send_text(json.dumps(await out.get()))

        studio.listeners.add(listener)
        listener({"type": "hello", "version": version})      # a window from before an update reloads itself
        listener(studio.state())
        listener({"type": "talk_all", "lines": list(studio.talk.said), "log": list(studio.leader.log)})
        sender = asyncio.create_task(send())
        try:
            while True:
                text = await ws.receive_text()
                try:
                    studio.do(json.loads(text))
                except Exception as exc:  # noqa: BLE001 - a bad request is told, not fatal
                    log.warning("request %s: %r", text[:200], exc)
                    listener({"type": "problem", "text": str(exc) if isinstance(exc, songs.SongError) else "That did not work."})
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            studio.listeners.discard(listener)
            sender.cancel()

    @app.get("/")
    def page() -> FileResponse:
        return FileResponse(HERE / "static/index.html")

    app.mount("/", StaticFiles(directory=HERE / "static"), name="static")
    return app


__all__ = ["make_app"]
