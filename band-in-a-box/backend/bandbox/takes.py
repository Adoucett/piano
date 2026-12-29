"""The last few minutes, always remembered: what the pianist played and what the band did.

The band process stamps and numbers everything that happens and sends it here.
:class:`TakeBuffer` keeps the newest part in memory; :func:`save` puts a snapshot
of it in a folder of its own, as exact JSON and as a MIDI file for any sequencer.

All times are seconds on the band process's ``perf_counter``. A band process that
restarts has a new clock, so what came before it is never mixed in.
"""
from __future__ import annotations

import gzip
import json
import os
import re
import unicodedata
import uuid
from bisect import bisect_right
from collections import Counter, deque
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import mido

SCHEMA, VERSION = "bandbox-take", 1
TPB = 960                        # ticks per beat in the MIDI file
PEDALS = range(64, 70)           # controllers that are "down" when not zero
CLOSE_S = 20e-6                  # a barline this close to its true time needs no new tempo
WHY = {"gap": "items missing from the sequence", "lost": "items the band had no room to record",
       "limit": "older items dropped because the buffer was full", "restart": "items from before the band restarted"}


# ----- the piano's keys and pedals ---------------------------------------------------------

def _is_note(raw: list[int]) -> bool:
    return len(raw) == 3 and raw[0] & 0xF0 == 0x90 and raw[2] > 0


def _follow(raw: list[int], what: Any, keys: dict, controls: dict) -> None:
    """Keep ``keys`` and ``controls`` (what is down now) up to date with one MIDI message."""
    if len(raw) != 3 or raw[0] >= 0xF0:
        return
    kind, ch, a, b = raw[0] & 0xF0, raw[0] & 0x0F, raw[1], raw[2]
    if kind == 0x90 and b:
        keys[ch, a] = what
    elif kind in (0x80, 0x90):
        keys.pop((ch, a), None)
    elif kind == 0xE0 or (kind == 0xB0 and a in PEDALS):
        name = (ch, "bend" if kind == 0xE0 else a)
        if (a, b) == (0, 64) if kind == 0xE0 else b == 0:
            controls.pop(name, None)
        else:
            controls[name] = what
    elif kind == 0xB0 and (a == 120 or a >= 123):         # all sound off, all notes off
        for k in [k for k in keys if k[0] == ch]:
            del keys[k]
    elif kind == 0xB0 and a == 121:                       # reset all controllers
        for k in [k for k in controls if k[0] == ch]:
            del controls[k]


# ----- what must be known at the start of the window ------------------------------------------

class _Carried:
    """The state of things just before the oldest item kept: fed every item that ages out."""

    def __init__(self) -> None:
        self.play: dict | None = None            # the last "play", and what was asked after it
        self.cmds: list[dict] = []
        self.bar: dict | None = None
        self.stopped: dict | None = None         # the band had stopped since that "play"
        self.piano: dict | None = None           # the last in_open or in_lost
        self.keys: dict[tuple, dict] = {}
        self.controls: dict[tuple, dict] = {}
        self.sounding: dict[tuple, dict] = {}    # the band's own notes
        self.planned: dict[Any, dict] = {}       # written, but not yet played or dropped
        self._room = 256

    def fold(self, it: dict) -> None:
        k = it["k"]
        if k == "in":
            _follow(it["raw"], it, self.keys, self.controls)
        elif k == "on":
            self.sounding[it["slot"], it["ch"], it["key"]] = it
            self.planned.pop(it.get("id"), None)
        elif k == "off":
            self.sounding.pop((it["slot"], it["ch"], it["key"]), None)
        elif k == "planned":
            self.planned[it["id"]] = it
            if len(self.planned) > 4096:
                self.planned = {i: p for i, p in self.planned.items() if p["at"] >= it["t"] - 1}
        elif k == "dropped":
            self.planned.pop(it.get("id"), None)
        elif k == "bar":
            self.bar = it
        elif k == "cmd":
            self._command(it)
        elif k in ("in_open", "in_lost"):
            self.piano = it
            if k == "in_lost":
                self.keys, self.controls = {}, {}
        elif k in ("stopped", "panic"):
            self.sounding = {}
            if k == "stopped":
                self.stopped = it

    def _command(self, it: dict) -> None:
        op = it["c"].get("op")
        if op == "play":
            self.play, self.cmds, self.stopped, self._room = it, [], None, 256
            return
        if op == "chart":                        # replaces the chart before it, not the tweaks
            self.cmds = [x for x in self.cmds if x["c"].get("op") != "chart"]
        self.cmds.append(it)
        if len(self.cmds) > self._room:          # hours of dragged knobs: only the last word counts
            last = {(x["c"].get("op"), x["c"].get("slot"), tuple(sorted(x["c"]))): i for i, x in enumerate(self.cmds)}
            self.cmds = [self.cmds[i] for i in sorted(last.values())]
            self._room = 2 * len(self.cmds) + 256

    def context(self, start: float) -> dict:
        return {"play": self.play, "cmds": list(self.cmds), "bar": self.bar, "stopped": self.stopped, "piano": self.piano,
                "keys": list(self.keys.values()), "controls": list(self.controls.values()), "sounding": list(self.sounding.values()),
                "planned": [p for p in self.planned.values() if p["at"] >= start - 1]}


# ----- the buffer ---------------------------------------------------------------------------------

class TakeBuffer:
    """The last ``seconds`` of everything. Use it from one thread; it never touches the disk.
    The items given to it must not be changed afterwards."""

    def __init__(self, seconds: float = 300, limit: int = 500_000) -> None:
        self.seconds, self.limit = seconds, max(1, limit)
        self._earlier: list[dict] = []           # band processes before this one
        self._begin()

    def _begin(self) -> None:
        self._items: deque[dict] = deque()
        self._carried = _Carried()
        self._epoch: dict | None = None
        self._next = 0                           # the number the next item should have
        self._newest = float("-inf")
        self._notes = 0                          # note-ons of the pianist in the buffer
        self._trouble: deque[tuple[float, str, int]] = deque()   # t, why, count
        self._doubt: Counter = Counter()         # trouble older than the window, since the last "play"
        self._over, self._over_t = 0, float("-inf")

    def add(self, items: Iterable[dict]) -> None:
        for it in items:
            n, k, t = it["n"], it["k"], it["t"]
            if k == "epoch" or n < self._next:   # numbers only go back when the process is new
                self._restart()
                self._epoch = it if k == "epoch" else None
            if n > self._next:
                self._trouble.append((t, "gap", n - self._next))
            self._next = n + 1
            if k == "lost":
                self._trouble.append((t, "lost", it["count"]))
            elif k == "in" and _is_note(it["raw"]):
                self._notes += 1
            self._items.append(it)
            if t > self._newest:
                self._newest = t
            self._trim()

    def _trim(self) -> None:
        cut = self._newest - self.seconds
        while self._items and self._items[0]["t"] < cut:
            self._age()
        if len(self._items) > self.limit:
            if self._over_t < cut:
                self._over = 0
            self._over, self._over_t = self._over + 1, self._items[0]["t"]
            self._age()
        while self._trouble and self._trouble[0][0] < cut:
            self._doubtful(*self._trouble.popleft())

    def _doubtful(self, t: float, why: str, count: int) -> None:
        play = self._carried.play                # a "play" since then has told us everything again
        if play is None or play["t"] < t:
            self._doubt[why] += count

    def _age(self) -> None:
        """The oldest item leaves, but what it changed is remembered."""
        it = self._items.popleft()
        self._carried.fold(it)
        if it["k"] == "in" and _is_note(it["raw"]):
            self._notes -= 1
        elif it["k"] == "cmd" and it["c"].get("op") == "play":
            self._doubt.clear()

    def _wall(self) -> float | None:
        """Wall time of the newest item."""
        return None if self._epoch is None else self._epoch["wall"] + self._newest - self._epoch["t"]

    def _restart(self) -> None:
        if self._items:
            self._earlier = [*self._earlier[-19:], {"until": self._wall(), "items": len(self._items)}]
        self._begin()

    def _problems(self) -> list[dict]:
        found: Counter = Counter()
        for _, why, count in self._trouble:
            found[why] += count
        if self._over and self._over_t >= self._newest - self.seconds:
            found["limit"] = self._over
        now = self._wall()
        for e in self._earlier:
            if not self._items:
                near = True
            elif now is None or e["until"] is None:      # cannot tell: say so if there was room for it
                near = self._newest - self._items[0]["t"] < self.seconds
            else:
                near = e["until"] >= now - self.seconds
            if near:
                found["restart"] += e["items"]
        return [{"why": why, "count": count, "text": f"{count} {WHY[why]}"} for why, count in found.items()]

    def _start(self) -> float:
        """The earliest time in the buffer (a barline is reported just after it)."""
        return min((min(i["t"], i["at"]) if i["k"] == "bar" else i["t"] for i in self._items), default=0.0)

    def snapshot(self) -> dict:
        """Everything in the window, as a plain dict ready for JSON. ``context`` is how things
        stood just before the first item; ``context["doubt"]`` counts items that went missing
        before the window, which may have changed that."""
        t0, problems = self._start(), self._problems()
        return {"schema": SCHEMA, "version": VERSION, "uuid": str(uuid.uuid4()), "created": datetime.now().astimezone().isoformat(),
                "complete": not problems, "problems": problems, "t0": t0, "seconds": self._newest - t0 if self._items else 0.0,
                "context": {"epoch": self._epoch, **self._carried.context(t0), "doubt": dict(self._doubt)}, "items": list(self._items)}

    def clear(self) -> None:
        """Forget what was played. The band may still be going, so how things stand now is kept."""
        while self._items:
            self._age()
        self._notes = 0
        self._earlier, self._over = [], 0
        while self._trouble:
            self._doubtful(*self._trouble.popleft())

    def info(self) -> dict:
        """``notes`` counts what the pianist played, not the band."""
        problems = self._problems()
        return {"seconds": max(0.0, self._newest - self._items[0]["t"]) if self._items else 0.0, "notes": self._notes,
                "complete": not problems, "problems": problems}


# ----- on disk ------------------------------------------------------------------------------------

def _slug(title: str) -> str:
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:48].rstrip("-") or "take"


def _new_folder(folder: Path, name: str) -> Path:
    """Make a folder that was not there before, whatever else is being saved."""
    folder.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        path = folder / (name if n == 1 else f"{name}-{n}")
        try:
            path.mkdir()
            return path
        except FileExistsError:
            n += 1


def save(snapshot: dict, folder: Path | str, title: str = "") -> Path:
    """Write ``take.json`` and ``take.mid`` in a new folder, and return that. Slow: call it
    in a thread. The JSON goes first, so it is safe even if the MIDI file cannot be made."""
    text = json.dumps(snapshot, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    when = datetime.fromisoformat(snapshot["created"])
    path = _new_folder(Path(folder), f"{when:%Y-%m-%d_%H-%M-%S}_{_slug(title)}")
    new = path / "take.json.tmp"
    new.write_text(text, encoding="utf-8")
    os.replace(new, path / "take.json")
    new = path / "take.mid.tmp"
    to_midi(snapshot, title).save(str(new))
    os.replace(new, path / "take.mid")
    return path


def load(path: Path | str) -> dict:
    """The snapshot in a take's folder (or in the ``take.json`` itself), or a whole session's."""
    path = Path(path)
    log = next((p for p in (path / "session.jsonl.gz", path / "session.jsonl") if p.exists()), None) if path.is_dir() else path
    if log is not None and log.name.startswith("session.jsonl"):
        return _load_session(log)
    take = json.loads((path / "take.json" if path.is_dir() else path).read_text(encoding="utf-8"))
    if not isinstance(take, dict) or take.get("schema") != SCHEMA:
        raise ValueError(f"{path} is not a Band Box take")
    if take.get("version") != VERSION:
        raise ValueError(f"{path} is a take of version {take.get('version')}; this app reads version {VERSION}")
    return take


def _load_session(path: Path) -> dict:
    """A session as if it were one long take. A last line cut short by a crash is left out."""
    items, broken = [], 0
    with (gzip.open if path.suffix == ".gz" else open)(path, "rt", encoding="utf-8") as f:
        first = json.loads(f.readline())
        for text in f:
            try:
                items.append(json.loads(text))
            except ValueError:
                broken += 1
    head = first["head"]
    if head.get("schema") != SCHEMA or head.get("version") != VERSION:
        raise ValueError(f"{path} was not made by this version of Band Box")
    gaps = sum(max(0, b["n"] - a["n"] - 1) for a, b in zip(items, items[1:]))
    found = {"gap": gaps, "lost": sum(i["count"] for i in items if i["k"] == "lost")}
    problems = [p for p in head["problems"] if p["why"] not in found] + [{"why": w, "count": n, "text": f"{n} {WHY[w]}"} for w, n in found.items() if n]
    return {**head, "title": first.get("title", ""), "complete": not problems and not broken, "problems": problems,
            "seconds": max((i["t"] for i in items), default=head["t0"]) - head["t0"], "items": items}


def human_events(take: dict) -> list[tuple[float, bytes]]:
    """What the piano sent, exactly as it came: (time, MIDI bytes)."""
    return [(i["t"], bytes(i["raw"])) for i in take["items"] if i["k"] == "in"]


# ----- as a MIDI file -----------------------------------------------------------------------------

class _Grid:
    """The tempo map: barlines where the band's barlines were, and any time as a tick.

    A MIDI tempo is a whole number of microseconds, so each bar makes up for the
    rounding of the one before; nothing adds up over a long take."""

    def __init__(self, take: dict) -> None:
        self.t0 = take["t0"]
        self.tempos: list[tuple[int, float, int]] = []       # tick, seconds from t0, microseconds per beat
        self.meters: list[tuple[int, int, int]] = []         # tick, beats, unit
        self._tick, self._now = 0, 0.0
        bars: list[dict] = []
        for i in take["items"]:
            if i["k"] == "bar" and (not bars or i["at"] - bars[-1]["at"] > 0.001):
                bars.append(i)
        last = bars[-1] if bars else take["context"].get("bar") or {"spb": 0.5, "meter": 4}
        if bars and bars[0]["at"] - self.t0 > 1e-4:          # up to the first barline
            self._fill(bars[0]["at"] - self.t0, bars[0])
        for bar, following in zip(bars, bars[1:]):
            end, whole = following["at"] - self.t0, bar["meter"] * bar["spb"]
            if end - self._now >= 1.5 * whole:               # the band stopped, or bars are missing
                self._run(self._now + whole, int(bar["meter"]), 4, bar["spb"])
            self._fill(end, bar)
        self._meter(int(last["meter"]), 4)
        self._tempo(round(last["spb"] * 1e6))
        self._starts = [s for _, s, _ in self.tempos]

    def _meter(self, beats: int, unit: int) -> None:
        if not self.meters or self.meters[-1][1:] != (beats, unit):
            self.meters.append((self._tick, beats, unit))

    def _tempo(self, us: int) -> None:
        us = max(1, min(0xFFFFFF, us))
        if not self.tempos or self.tempos[-1][2] != us:
            self.tempos.append((self._tick, self._now, us))

    def _run(self, end: float, beats: int, unit: int, spb: float) -> None:
        """One bar, from here to ``end``."""
        ticks = beats * TPB * 4 // unit
        exact = round((end - self._now) * 1e6 * TPB / ticks)
        likely = [self.tempos[-1][2]] if self.tempos else []
        us = next((u for u in (*likely, round(spb * 1e6)) if abs(self._now + ticks * u / TPB / 1e6 - end) <= CLOSE_S), exact)
        us = max(1, min(0xFFFFFF, us))
        self._meter(beats, unit)
        self._tempo(us)
        self._tick += ticks
        self._now += ticks * us / TPB / 1e6

    def _fill(self, end: float, bar: dict) -> None:
        """Bars from here to ``end``, near the tempo of ``bar`` but made to fit exactly.
        Too little time for a bar gets a short one instead of an absurd tempo."""
        start, length, spb, meter = self._now, end - self._now, bar["spb"], int(bar["meter"])
        if length >= 0.75 * meter * spb:
            n = max(1, round(length / (meter * spb)))
            for i in range(1, n + 1):
                self._run(start + length * i / n, meter, 4, spb)
            return
        for unit in (4, 8, 16, 32):
            beats = round(length / (spb * 4 / unit))
            if beats >= 2:
                break
        self._run(end, max(1, beats), unit, spb)

    def tick(self, t: float) -> int:
        s = max(0.0, t - self.t0)
        tick, start, us = self.tempos[max(0, bisect_right(self._starts, s) - 1)]
        return tick + max(0, round((s - start) * 1e6 / us * TPB))


class _Track:
    def __init__(self, name: str) -> None:
        self.midi, self.at = mido.MidiTrack(), 0
        self.midi.append(mido.MetaMessage("track_name", name=name.encode("latin-1", "replace").decode("latin-1"), time=0))

    def add(self, tick: int, message: Any) -> None:
        tick = max(tick, self.at)
        self.midi.append(message.copy(time=tick - self.at))
        self.at = tick

    def let_go(self, tick: int, held: dict[tuple[int, int], int]) -> None:
        """Note-offs for ``held``: (channel, key) -> the tick it began."""
        for (ch, key), began in sorted(held.items(), key=lambda h: h[1]):
            self.add(max(tick, began + 1), mido.Message("note_off", channel=ch, note=key, velocity=0))
        held.clear()


def _piano_track(take: dict, grid: _Grid, end: int) -> _Track:
    track, held = _Track("Piano (as played)"), {}

    def send(raw: list[int], tick: int) -> None:
        if not raw or not (0x80 <= raw[0] <= 0xF0):          # clock and the like have no place in a file
            return
        try:
            message = mido.Message.from_bytes(raw)
        except ValueError:                                   # broken off halfway; the JSON has it
            return
        track.add(tick, message)
        _follow(raw, track.at, held, {})

    for it in (*take["context"]["controls"], *take["context"]["keys"]):
        send(it["raw"], 0)
    for it in take["items"]:
        if it["k"] == "in":
            send(it["raw"], grid.tick(it["t"]))
        elif it["k"] == "in_lost":                           # their note-offs will never come
            track.let_go(grid.tick(it["t"]), held)
    track.let_go(end, held)
    return track


def _band_tracks(take: dict, grid: _Grid, end: int) -> list[_Track]:
    names: dict[str, str] = {}
    commands = [take["context"]["play"], *take["context"]["cmds"], *(i for i in take["items"] if i["k"] == "cmd")]
    for c in commands:
        for s in (c["c"].get("strips") or ()) if c else ():
            names.setdefault(s["slot"], s.get("name") or "")
    tracks: dict[str, tuple[_Track, dict]] = {}

    def on(it: dict, tick: int) -> None:
        slot, where = it["slot"], (it["ch"], it["key"])
        if slot not in tracks:
            name, plain = names.get(slot, ""), slot.capitalize()
            tracks[slot] = _Track(plain if name in ("", plain) else f"{name} ({slot})"), {}
        track, held = tracks[slot]
        if where in held:                                    # struck again while down: one off for each on
            track.let_go(tick, {where: held.pop(where)})
        track.add(tick, mido.Message("note_on", channel=it["ch"] % 16, note=it["key"], velocity=max(1, min(127, it["vel"]))))
        held[where] = track.at

    for it in take["context"]["sounding"]:
        on(it, 0)
    for it in take["items"]:
        if it["k"] == "on":
            on(it, grid.tick(it["t"]))
        elif it["k"] == "off" and it["slot"] in tracks:
            track, held = tracks[it["slot"]]
            where = it["ch"], it["key"]
            if where in held:
                track.let_go(grid.tick(it["t"]), {where: held.pop(where)})
        elif it["k"] in ("stopped", "panic"):
            for track, held in tracks.values():
                track.let_go(grid.tick(it["t"]), held)
    for track, held in tracks.values():
        track.let_go(end, held)
    return [track for track, _ in tracks.values()]


def to_midi(take: dict, title: str = "") -> mido.MidiFile:
    """The take as a type 1 file: tempo and meter, the piano as played, a track for each
    musician with the notes that really went out. Nothing is quantised."""
    grid = _Grid(take)
    end = grid.tick(take["t0"] + take["seconds"])
    conductor = _Track(title or "Band Box")
    changes = [(tick, 0, mido.MetaMessage("time_signature", numerator=beats, denominator=unit)) for tick, beats, unit in grid.meters]
    changes += [(tick, 1, mido.MetaMessage("set_tempo", tempo=us)) for tick, _, us in grid.tempos]
    for tick, _, message in sorted(changes, key=lambda c: c[:2]):
        conductor.add(tick, message)
    out = mido.MidiFile(type=1, ticks_per_beat=TPB)
    for track in (conductor, _piano_track(take, grid, end), *_band_tracks(take, grid, end)):
        track.add(end, mido.MetaMessage("end_of_track"))
        out.tracks.append(track.midi)
    return out


__all__ = ["SCHEMA", "TakeBuffer", "VERSION", "human_events", "load", "save", "to_midi"]
