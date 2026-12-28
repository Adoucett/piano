"""Guess what he is playing, in a process of its own. Experimental, off by default.

It is given copies of the piano's notes and the band's barlines, and says what it
thinks. That is all it can do: nothing here has a way to reach the band, the mixer
or the song on the stand. A guess only appears on the page.

As a program it reads JSON lines ``{"in": [[t, [bytes]], ...]}``, ``{"bar": [t, spb, meter]}``
or ``{"gone": t}`` and writes ``{"ready": tunes}`` and then a guess whenever it changes.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
EVERY_S = 0.6                    # how often it thinks, at most
FULL = 2**20                     # bytes waiting for it before notes are left out


class Shadow:
    """The app's end: starts the process, passes notes on, hands guesses to ``tell``."""

    def __init__(self, tell: Callable[[dict], None], command: tuple[str, ...] = (sys.executable, "-m", "backend.bandbox.shadow")) -> None:
        self.tell, self.command = tell, command
        self.missed = 0
        self._process: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task | None = None

    @property
    def on(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        if not self.on:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _run(self) -> None:
        p = None
        try:
            p = self._process = await asyncio.create_subprocess_exec(*self.command, cwd=ROOT, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
            async for line in p.stdout:
                self.tell({"type": "guess", **json.loads(line)})
            self.tell({"type": "guess", "status": "off", "problem": "The listener stopped."})
        except asyncio.CancelledError:
            self.tell({"type": "guess", "status": "off"})
            raise
        except Exception:  # noqa: BLE001 - it is only a guess: the band does not notice
            log.exception("shadow")
            self.tell({"type": "guess", "status": "off", "problem": "The listener could not start."})
        finally:
            self._process = None
            if p is not None and p.returncode is None:
                p.kill()
                await p.wait()

    def hear(self, items: list[dict]) -> None:
        """Copies of what was recorded. Never waits: if it cannot keep up it misses some."""
        p = self._process
        if p is None or p.returncode is not None:
            return
        lines, notes = [], []
        for i in items:
            if i["k"] == "in":
                notes.append([i["t"], i["raw"]])
                continue
            if i["k"] not in ("bar", "in_lost", "epoch"):
                continue
            if notes:
                lines.append({"in": notes})
                notes = []
            lines.append({"bar": [i["at"], i["spb"], i["meter"]]} if i["k"] == "bar" else {"gone": i["t"]})
        if notes:
            lines.append({"in": notes})
        if not lines:
            return
        if p.stdin.transport.get_write_buffer_size() > FULL:
            self.missed += len(items)
            return
        p.stdin.write("".join(json.dumps(x) + "\n" for x in lines).encode())


def main() -> None:
    os.nice(10)                                  # everybody else goes first
    from ..recognition import Index, Recogniser
    from .songs import Library

    say = lambda **k: print(json.dumps(k), flush=True)
    library = Library()
    index = Index.build([library.get(row[0]) for row in library.index()])
    ears = Recogniser(index)
    say(status="listening", ready=len(index))
    waiting: list[dict] = []
    lock, news, over = threading.Lock(), threading.Event(), threading.Event()

    def read() -> None:
        for line in sys.stdin:
            with lock:
                waiting.append(json.loads(line))
            news.set()
        over.set()
        news.set()

    threading.Thread(target=read, daemon=True).start()
    shown: Any = None
    while not over.is_set():
        news.wait()
        news.clear()
        with lock:
            got, waiting[:] = list(waiting), []
        t0 = time.perf_counter()
        for m in got:
            if "in" in m:
                for t, raw in m["in"]:
                    ears.feed(t, bytes(raw))
            elif "bar" in m:
                ears.bar(*m["bar"])
            else:
                ears.let_go(m["gone"])
        guess = ears.guess().as_dict()
        guess["candidates"] = guess["candidates"][:3]
        ms = round((time.perf_counter() - t0) * 1000, 1)
        if guess != shown:
            shown = guess
            say(**guess, ms=ms)
        time.sleep(EVERY_S)


if __name__ == "__main__":
    main()


__all__ = ["Shadow"]
