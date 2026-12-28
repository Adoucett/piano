"""Run the director out of the band's way: its own low-priority process.

Reads one :class:`~backend.director.mock.Summary` as JSON a line on stdin and
writes one :class:`~backend.director.mock.Direction` a line on stdout. The
:class:`Director` handle is what the band would hold; it starts nothing until
asked, drops a summary rather than wait if the pipe is full, and its
:meth:`Director.active` returns a direction only while it is in date - otherwise
``None``, and the band falls back to playing for itself.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from pathlib import Path
from typing import Callable

from .mock import Direction, Summary, decide

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
FULL = 1 << 16          # bytes waiting for the director before a summary is dropped


def run(read_line: Callable[[], "str | None"], write: Callable[[str], None]) -> None:
    """The core loop, testable without a real subprocess: summaries in, directions out."""
    while True:
        line = read_line()
        if line is None:
            break
        line = line.strip()
        if not line:
            continue
        try:
            summary = Summary.from_dict(json.loads(line))
        except (ValueError, TypeError):
            continue
        write(json.dumps(decide(summary).as_dict()))


def main() -> None:
    os.nice(10)                                  # everybody else goes first
    lines = iter(sys.stdin)
    run(lambda: next(lines, None), lambda s: (sys.stdout.write(s + "\n"), sys.stdout.flush()))


class Director:
    """An async handle the band could hold. Off until started; touches no output."""

    def __init__(self, tell: Callable[[dict], None] = lambda _: None) -> None:
        self.tell = tell
        self.on = False
        self._process: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task | None = None
        self._current: Direction | None = None

    def start(self) -> None:
        if not self.on:
            self.on = True
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self.on = False
        if self._task is not None:
            self._task.cancel()
        p = self._process
        if p is not None and p.returncode is None:
            p.kill()
            await p.wait()
        self._process = None
        self._current = None

    def send(self, summary: Summary) -> None:
        """Hand the director a summary. Never waits: if it is behind, this is dropped."""
        p = self._process
        if p is None or p.returncode is not None:
            return
        if p.stdin.transport.get_write_buffer_size() > FULL:
            return
        p.stdin.write((json.dumps(summary.as_dict()) + "\n").encode())

    def active(self, bar: int) -> Direction | None:
        """The current direction if it is still in date for ``bar``, else None."""
        d = self._current
        return d if (d is not None and d.active_at(bar)) else None

    async def _run(self) -> None:
        p = None
        try:
            p = self._process = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "backend.director.process", cwd=ROOT,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
            async for line in p.stdout:
                try:
                    self._current = Direction.from_dict(json.loads(line))
                except (ValueError, TypeError):
                    continue
                self.tell({"type": "direction", **self._current.as_dict()})
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - it is only advice; the band does not depend on it
            log.exception("director")
        finally:
            self._process = None
            if p is not None and p.returncode is None:
                p.kill()
                await p.wait()


if __name__ == "__main__":
    main()


__all__ = ["Director", "run"]
