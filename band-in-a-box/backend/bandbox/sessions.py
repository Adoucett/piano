"""Every session on disk while it happens, so nothing he plays is lost and all of it can be learned from.

A session begins with the first note he plays and ends when he has been away for a while.
It is a folder with one line of JSON for each thing that happened (``session.jsonl``), written
within a second or two by a thread of its own. When it is over the file is packed, and a MIDI
file is put beside it. :func:`~backend.bandbox.takes.load` reads it like any take.
"""
from __future__ import annotations

import gzip
import json
import logging
import os
import queue
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable

from . import takes

log = logging.getLogger(__name__)
AWAY_S, AWAY_PLAYING_S = 180, 900      # no note from him: with the band silent, and with it playing
BEFORE_S = 10                          # how much from before his first note is kept
OLD_S = 60                             # a file nobody has written to for this long was left by a crash


class SessionLog:
    """Use it from one thread; only its own thread touches the disk."""

    def __init__(self, folder: Path, tell: Callable[[dict], None] = lambda m: None, on: bool = True) -> None:
        self.folder, self.tell, self.on = folder, tell, on
        self.path: Path | None = None
        self.notes = 0
        self._before = takes.TakeBuffer(seconds=BEFORE_S)
        self._next = 0
        self._began = self._last = 0.0
        self._work: queue.SimpleQueue = queue.SimpleQueue()
        self._thread: threading.Thread | None = None
        self._trouble: str | None = None         # from the thread, told at the next tick

    # ----- what happens ---------------------------------------------------------------------

    def add(self, items: list[dict], title: str = "") -> None:
        if not items:
            return
        if self.path is not None and (items[0]["n"] < self._next or any(i["k"] == "epoch" for i in items)):
            self.end()                           # a new band process has a new clock
        self._next = items[-1]["n"] + 1
        self._before.add(items)
        played = sum(i["k"] == "in" and takes._is_note(i["raw"]) for i in items)
        if played:
            self._last = time.monotonic()
        if self.path is None:
            if played and self.on:
                self._begin(title)
        else:
            self._do("write", items)
        if self.path is not None:
            self.notes += played

    def tick(self, playing: bool) -> None:
        """Call this now and then: it notices that he has gone, and tells the page how it goes."""
        if self._trouble is not None:
            trouble, self._trouble, self.path = self._trouble, None, None
            self.tell({"type": "problem", "text": f"Recording this session stopped: {trouble}"})
            self.tell(self.info())
        if self.path is None:
            return
        if time.monotonic() - self._last > (AWAY_PLAYING_S if playing else AWAY_S):
            self.end()
        else:
            self.tell(self.info())

    def switch(self, on: bool) -> None:
        self.on = on
        if not on:
            self.end()
        self.tell(self.info())

    def info(self) -> dict:
        on = self.path is not None
        return {"type": "session", "wanted": self.on, "on": on, "notes": self.notes if on else 0,
                "seconds": round(time.monotonic() - self._began) if on else 0, "name": self.path.name if on else ""}

    def _begin(self, title: str) -> None:
        head = self._before.snapshot()
        try:
            self.path = takes._new_folder(self.folder, f"{datetime.now():%Y-%m-%d_%H-%M-%S}_{takes._slug(title)}")
        except OSError as exc:
            self.on = False
            self.tell({"type": "problem", "text": f"Your playing is not being recorded: {exc}"})
            return
        self.notes, self._began = 0, time.monotonic()
        items = head.pop("items")
        self._do("open", (self.path, title, head))
        self._do("write", items)
        self.tell(self.info())

    def end(self) -> None:
        if self.path is None:
            return
        self.path = None
        self._do("close", None)
        self.tell(self.info())

    # ----- the thread that writes ---------------------------------------------------------------

    def _do(self, what: str, data: Any) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._write, name="sessions", daemon=True)
            self._thread.start()
        self._work.put((what, data))

    def recover(self) -> None:
        """Finish what a crash left behind."""
        self._do("recover", None)

    def close(self, wait: float = 20) -> None:
        self.end()
        if self._thread is not None:
            self._work.put(("leave", None))
            self._thread.join(wait)
            self._thread = None

    def _write(self) -> None:
        file, path = None, None
        while True:
            what, data = self._work.get()
            try:
                if what == "open":
                    path, title, head = data
                    file = open(path / "session.jsonl", "w", encoding="utf-8")
                    file.write(_line({"session": 1, "title": title, "head": head}))
                    file.flush()
                elif what == "write" and file is not None:
                    file.write("".join(map(_line, data)))
                    file.flush()
                elif what == "close" and file is not None:
                    file.close()
                    file = None
                    finish(path)
                elif what == "recover":
                    for left in sorted(self.folder.glob("*/session.jsonl")):
                        if time.time() - left.stat().st_mtime > OLD_S:
                            finish(left.parent)
                elif what == "leave":
                    return
            except Exception as exc:  # noqa: BLE001 - tell him: he counts on it
                log.exception("recording the session")
                if what in ("open", "write"):
                    file, self._trouble = None, str(exc)


def _line(x: dict) -> str:
    return json.dumps(x, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n"


def finish(path: Path) -> None:
    """Pack a session and put a MIDI file beside it. The plain file goes only once the packed one reads back."""
    plain, packed, new = path / "session.jsonl", path / "session.jsonl.gz", path / "session.gz.tmp"
    with open(plain, "rb") as a, gzip.open(new, "wb", compresslevel=6) as b:
        shutil.copyfileobj(a, b)
    size = 0
    with gzip.open(new, "rb") as f:
        while block := f.read(2**20):
            size += len(block)
    if size != plain.stat().st_size:
        raise OSError(f"{new} is not whole")
    os.replace(new, packed)
    plain.unlink()
    midi = path / "session.mid.tmp"
    take = takes.load(path)
    takes.to_midi(take, take.get("title", "")).save(str(midi))
    os.replace(midi, path / "session.mid")


def all_of(folder: Path) -> Iterable[Path]:
    """Every session in a folder, oldest first."""
    return sorted({p.parent for p in folder.glob("*/session.jsonl*")})


__all__ = ["SessionLog", "all_of", "finish"]
