"""What is on the stand: the song, the style, the mix and every knob, kept in one
place. The app asks for changes; the band process carries them out."""
from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from collections import deque
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

from ..engine.genres import DEFAULT, GENRES
from ..engine.style_reactive import Tweaks
from .arrange import CYCLES, arrange, bar_of
from .mixer import Strip, strips_for
from .songs import HOME, Library

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]

# Every knob: lowest, highest value. Others are lists of choices.
RANGES = {"energy": (-0.4, 0.4), "busy": (-0.5, 0.5), "follow": (0, 2), "fills": (0, 2), "answers": (0, 2), "accents": (0, 2),
          "chords": (0.3, 1.7), "loose": (0, 2.5), "lay_back": (-25, 35), "swing": (0.5, 0.75)}
CHOICES = {"bass": ("auto", "two", "broken", "walk", "pedal"), "drums": ("auto", "brushes", "ride", "hats"), "trade": (0, 2, 4, 8)}
STRIP_RANGES = {"volume": (0, 127), "pan": (0, 127), "octave": (-2, 2), "program": (0, 127)}


def clean_tweaks(given: dict) -> dict:
    out: dict[str, Any] = {}
    for k, v in given.items():
        if k == "swing" and v is None:
            out[k] = None
        elif k in RANGES:
            low, high = RANGES[k]
            out[k] = round(max(low, min(high, float(v))), 3)
        elif k in CHOICES and v in CHOICES[k]:
            out[k] = v
        elif k == "drive":
            out[k] = bool(v)
    return out


class Studio:
    def __init__(self, home: Path = HOME, silent: bool = False) -> None:
        self.home, self.silent = home, silent
        self.library = Library(home)
        self.listeners: set[Callable[[dict], None]] = set()
        self.settings = self._read_settings()
        self.playing = "stopped"                 # stopped, counting, playing, ending
        self.piano, self.inputs, self.logic = "", [], False
        self.revision = 0
        self.plans: dict[int, dict] = {}
        self.at: dict | None = None              # the bar now sounding
        self.cue = 0                             # where the next start begins
        self.mix_logic: bool | None = None       # what "logic" was when the strips were laid out
        self._process: asyncio.subprocess.Process | None = None
        self._tasks: list[asyncio.Task] = []
        self._save_soon: asyncio.TimerHandle | None = None
        self._taps: deque[float] = deque(maxlen=6)
        self._closing = False
        s = self.settings
        self.tweaks = asdict(Tweaks()) | clean_tweaks(s.get("tweaks", {}))
        self.level = float(s.get("level", 0.85))
        self.count_in = s.get("count_in", 1) if s.get("count_in", 1) in (0, 1, 2) else 1
        self.remote = bool(s.get("remote", False))
        self.input = s.get("input")
        self.choruses, self.cycle, self.climb, self.loop = 0, "off", 0, None
        try:
            self._put_on_stand(self.library.get(s.get("last", "autumn-leaves")))
        except Exception:  # noqa: BLE001 - a song that has gone, a missing songbook
            self._put_on_stand(self.library.get("p-2-5-1-major"))

    # ----- settings ----------------------------------------------------------------------

    def _read_settings(self) -> dict:
        try:
            got = json.loads((self.home / "settings.json").read_text())
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError):
            return {}

    def _keep(self) -> None:
        """Write the settings, a moment from now: a dragged knob is one change, not fifty."""
        self.settings |= {"tweaks": self.tweaks, "level": self.level, "count_in": self.count_in, "remote": self.remote,
                          "input": self.input, "last": self.song["id"]}
        self.settings.setdefault("songs", {})[self.song["id"]] = {"genre": self.genre, "bpm": self.bpm, "shift": self.shift}
        if self._save_soon is not None:
            self._save_soon.cancel()
        try:
            self._save_soon = asyncio.get_running_loop().call_later(0.8, self._write_settings)
        except RuntimeError:                         # not running yet
            pass

    def _write_settings(self) -> None:
        self._save_soon = None
        self.home.mkdir(parents=True, exist_ok=True)
        new = self.home / "settings.tmp"
        new.write_text(json.dumps(self.settings, indent=1))
        new.replace(self.home / "settings.json")

    # ----- telling the app -----------------------------------------------------------------

    def tell(self, message: dict) -> None:
        for listener in list(self.listeners):
            listener(message)

    def state(self) -> dict:
        plan = self.plans[self.revision]
        return {"type": "state", "song": {k: v for k, v in self.song.items() if k not in ("hints", "bar_times")} | {"text": None},
                "has_times": bool(self.song.get("bar_times")), "genre": self.genre, "bpm": self.bpm, "shift": self.shift, "count_in": self.count_in,
                "choruses": self.choruses, "cycle": self.cycle, "climb": self.climb, "loop": self.loop, "cue": self.cue,
                "tweaks": self.tweaks, "strips": [asdict(s) for s in self.strips], "level": self.level,
                "playing": self.playing, "piano": self.piano, "inputs": self.inputs, "input": self.input, "logic": self.logic, "remote": self.remote,
                "printed": plan["printed"], "meter": plan["meter"], "rev": self.revision, "at": self.at if self.playing != "stopped" else None}

    def _changed(self, keep: bool = True) -> None:
        if keep:
            self._keep()
        self.tell(self.state())

    # ----- the song on the stand --------------------------------------------------------------

    def _put_on_stand(self, song: dict) -> None:
        before = self.settings.get("songs", {}).get(song["id"], {})
        self.song = song
        self.genre = before.get("genre") if before.get("genre") in GENRES else song["genre"] if song["genre"] in GENRES else DEFAULT
        self.bpm = int(before.get("bpm") or song["bpm"])
        self.shift = int(before.get("shift") or 0)
        self.loop, self.cue, self.cycle, self.climb, self.choruses = None, 0, "off", 0, 0
        self.strips = self._strips()
        self._plan()

    def _strips(self) -> list[Strip]:
        """The style's own mix, with whatever was changed in it before."""
        self.mix_logic = self.logic
        out = strips_for(GENRES[self.genre], self.logic)
        kept = self.settings.get("mix", {}).get(self.genre, {})
        for s in out:
            for k, v in kept.get(s.slot, {}).items():
                if k in Strip.__dataclass_fields__ and k not in ("slot", "name", "solo"):
                    setattr(s, k, v)
        return out

    def _plan(self) -> dict:
        self.revision += 1
        plan = arrange(self.song, genre=self.genre, shift=self.shift, loop=tuple(self.loop) if self.loop else None,
                       cycle=self.cycle, choruses=self.choruses)
        self.plans[self.revision] = plan
        for old in [r for r in self.plans if r < self.revision - 3]:
            del self.plans[old]
        return plan

    def _sheet(self) -> dict:
        """What the band needs to play the current plan."""
        p = self.plans[self.revision]
        return {"bars": p["bars"], "hints": p["hints"], "where": p["where"], "meter": p["meter"], "chorus": p["chorus"], "lead_in": p["lead_in"],
                "last": p["last"], "genre": self.genre, "rev": self.revision, "level": self.level}

    def _replan(self) -> None:
        self._plan()
        if self.playing != "stopped":
            self._send("chart", **self._sheet())

    # ----- what the app can ask for --------------------------------------------------------------

    def do(self, c: dict) -> None:
        name = str(c.get("do", ""))
        act = getattr(self, f"do_{name}", None)
        if act is None:
            raise ValueError(f"unknown request {name!r}")
        act(c)

    def do_load(self, c: dict) -> None:
        song = self.library.get(str(c["id"]))
        go_on = self.playing != "stopped"
        self._put_on_stand(song)
        recent = [i for i in self.settings.get("recent", []) if i != song["id"]]
        self.settings["recent"] = [song["id"], *recent][:30]
        self._changed()
        if go_on or c.get("play"):
            self.do_play({})

    def do_play(self, c: dict) -> None:
        plan = self.plans[self.revision]
        at = bar_of(plan, self.cue) if self.cue else 0
        if plan["last"] and at:
            plan["last"] = max(plan["last"], at + 2)
        self.playing, self.at = "counting" if self.count_in else "playing", None
        self._send("play", **self._sheet(), bpm=self.bpm, count_in=self.count_in, climb=self.climb, at=at,
                   strips=[asdict(s) for s in self.strips], tweaks=self.tweaks)
        self._changed(keep=False)

    def do_stop(self, c: dict) -> None:
        self._send("stop", now=bool(c.get("now")) or self.playing in ("ending", "counting"))

    def do_toggle(self, c: dict) -> None:
        (self.do_play if self.playing == "stopped" else self.do_stop)({})

    def do_tempo(self, c: dict) -> None:
        self.bpm = max(40, min(320, round(float(c["bpm"]))))
        self._send("tempo", bpm=self.bpm)
        self._changed()

    def do_tap(self, c: dict) -> None:
        now = time.monotonic()
        if self._taps and now - self._taps[-1] > 2:
            self._taps.clear()
        self._taps.append(now)
        if len(self._taps) >= 3:
            self.do_tempo({"bpm": 60 * (len(self._taps) - 1) / (self._taps[-1] - self._taps[0])})

    def do_genre(self, c: dict) -> None:
        if c["id"] not in GENRES:
            raise ValueError("no such style")
        self.genre = c["id"]
        g = GENRES[self.genre]
        if c.get("tempo") or not g.low <= self.bpm <= g.high:    # a bossa at 230 helps nobody
            self.bpm = g.bpm
            self._send("tempo", bpm=self.bpm)
        self.strips = self._strips()
        if self.playing != "stopped":
            self._send("strips", strips=[asdict(s) for s in self.strips])
        self._replan()
        self._changed()

    def do_shift(self, c: dict) -> None:
        self.shift = (int(c["by"]) + 5) % 12 - 5
        self._replan()
        self._changed()

    def do_loop(self, c: dict) -> None:
        a, z, n = c.get("from"), c.get("to"), len(self.song["bars"])
        self.loop = None
        if a is not None and z is not None:
            a, z = sorted((int(a), int(z)))
            self.loop = [max(0, a), min(n, z + 1)]
            self.cue = 0
        self._replan()
        self._changed(keep=False)

    def do_cycle(self, c: dict) -> None:
        if c["by"] not in CYCLES:
            raise ValueError("no such way round")
        self.cycle = c["by"]
        self._replan()
        self._changed(keep=False)

    def do_choruses(self, c: dict) -> None:
        self.choruses = max(0, min(50, int(c["n"])))
        self._replan()
        self._changed(keep=False)

    def do_climb(self, c: dict) -> None:
        self.climb = max(-20, min(20, int(c["bpm"])))
        self._send("climb", bpm=self.climb)
        self._changed(keep=False)

    def do_count_in(self, c: dict) -> None:
        self.count_in = max(0, min(2, int(c["bars"])))
        self._changed()

    def do_go(self, c: dict) -> None:
        """Jump to a bar: at the next barline if playing, else begin there next time."""
        bar = max(0, min(len(self.song["bars"]) - 1, int(c["bar"])))
        if self.playing == "stopped":
            self.cue = 0 if bar == self.cue else bar
            self._changed(keep=False)
        else:
            self._send("chart", **self._sheet(), at=bar_of(self.plans[self.revision], bar))

    def do_tweak(self, c: dict) -> None:
        self.tweaks |= clean_tweaks(c.get("set", {}))
        self._send("tweaks", **self.tweaks)
        self._changed()

    def do_reset_tweaks(self, c: dict) -> None:
        self.tweaks = asdict(Tweaks())
        self._send("tweaks", **self.tweaks)
        self._changed()

    def do_strip(self, c: dict) -> None:
        strip = next((s for s in self.strips if s.slot == c.get("slot")), None)
        if strip is None:
            return
        change: dict[str, Any] = {}
        for k, v in (c.get("set") or {}).items():
            if k in STRIP_RANGES:
                low, high = STRIP_RANGES[k]
                change[k] = max(low, min(high, int(v)))
            elif k in ("on", "solo"):
                change[k] = bool(v)
            elif k == "out" and v in ("synth", "logic"):
                change[k] = v
        for k, v in change.items():
            setattr(strip, k, v)
        kept = self.settings.setdefault("mix", {}).setdefault(self.genre, {}).setdefault(strip.slot, {})
        kept |= {k: v for k, v in change.items() if k != "solo"}
        if change:
            self._send("strip", slot=strip.slot, **change)
        self._changed()

    def do_reset_mix(self, c: dict) -> None:
        self.settings.get("mix", {}).pop(self.genre, None)
        self.strips = self._strips()
        self._send("strips", strips=[asdict(s) for s in self.strips])
        self._changed()

    def do_level(self, c: dict) -> None:
        self.level = max(0.0, min(1.0, float(c["value"])))
        self._send("level", value=self.level)
        self._changed()

    def do_input(self, c: dict) -> None:
        self.input = None if c.get("name") is None else str(c["name"])
        self._send("piano", name=self.input)
        self._changed()

    def do_remote(self, c: dict) -> None:
        self.remote = bool(c["on"])
        self._send("remote", on=self.remote)
        self._changed()

    def do_favourite(self, c: dict) -> None:
        have = self.settings.setdefault("favourites", [])
        song_id = str(c["id"])
        have.remove(song_id) if song_id in have else have.append(song_id)
        self._keep()
        self.tell({"type": "favourites", "ids": have})

    def song_saved(self, song: dict) -> None:
        """A song on the stand was edited: put the new version up, without stopping."""
        if song["id"] != self.song["id"]:
            return
        self.song = song
        if self.loop and self.loop[1] > len(song["bars"]):
            self.loop = None
        self._replan()
        self._changed()

    # ----- the band process ---------------------------------------------------------------------

    async def open(self) -> None:
        self._tasks = [asyncio.create_task(self._run_band())]

    async def close(self) -> None:
        self._closing = True
        if self._save_soon is not None:
            self._save_soon.cancel()
            self._write_settings()
        p = self._process
        if p is not None and p.returncode is None:
            p.stdin.close()                          # the band silences itself and leaves
            try:
                await asyncio.wait_for(p.wait(), 4)
            except asyncio.TimeoutError:
                p.kill()
        for t in self._tasks:
            t.cancel()

    def _send(self, op: str, **data: Any) -> None:
        p = self._process
        if p is not None and p.returncode is None:
            p.stdin.write((json.dumps({"op": op, **data}) + "\n").encode())

    async def _run_band(self) -> None:
        import os
        falls = 0
        while not self._closing:
            started = time.monotonic()
            env = {**os.environ, **({"BANDBOX_SILENT": "1"} if self.silent else {})}
            self._process = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "backend.bandbox.band", cwd=ROOT, env=env, limit=2**22,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
            self._send("piano", name=self.input)
            self._send("remote", on=self.remote)
            async for line in self._process.stdout:
                try:
                    self._heard(json.loads(line))
                except Exception:  # noqa: BLE001
                    log.exception("from the band: %s", line[:200])
            await self._process.wait()
            if self._closing:
                return
            self.playing, self.at = "stopped", None
            falls = falls + 1 if time.monotonic() - started < 10 else 1
            self.tell({"type": "problem", "text": "The band fell over and is getting back up."})
            self._changed(keep=False)
            await asyncio.sleep(min(10, falls))

    def _heard(self, e: dict) -> None:
        kind = e["ev"]
        if kind == "frame":
            self.tell({"type": "frame", "hits": e["hits"], "keys": e["keys"]})
        elif kind == "bar":
            plan = self.plans.get(e["rev"])
            if plan is None:
                return
            n = len(plan["bars"])
            i = e["bar"] % n
            self.at = {"rev": e["rev"], "bar": plan["where"][i], "printed": plan["keys"][i], "chorus": max(0, e["bar"] - plan["lead_in"]) // plan["chorus"] + 1,
                       "ending": plan["last"] is not None and e["bar"] >= n, "at": e["at"], "spb": e["spb"], "bpm": e["bpm"], "meter": e["meter"]}
            if e["bpm"] != self.bpm and self.climb:
                self.bpm = e["bpm"]
            if self.playing == "counting":
                self.playing = "playing"
                self._changed(keep=False)
            self.tell({"type": "bar", **self.at})
        elif kind == "plan":
            self.tell({"type": "plan", **{k: v for k, v in e.items() if k != "ev"}})
        elif kind == "count":
            self.tell({"type": "count", **{k: v for k, v in e.items() if k != "ev"}})
        elif kind == "ending":
            self.playing = "ending"
            self._changed(keep=False)
        elif kind == "stopped":
            if e["rev"] == self.revision:        # not the tune before this one, making way
                self.playing, self.at = "stopped", None
                self._changed(keep=False)
        elif kind == "playing":
            self.playing = "counting" if self.count_in else "playing"
        elif kind == "remote":
            self.do_toggle({})
        elif kind == "piano":
            self.piano, self.inputs = e["name"], e["inputs"]
            self._changed(keep=False)
        elif kind == "logic":
            self.logic = e["on"]
            if self.playing == "stopped" and self.mix_logic != self.logic:
                self.strips = self._strips()
            self._changed(keep=False)
        elif kind == "problem":
            self.tell({"type": "problem", "text": e["text"]})


__all__ = ["CHOICES", "RANGES", "Studio"]
