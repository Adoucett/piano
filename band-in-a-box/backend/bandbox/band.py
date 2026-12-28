"""The band, in a process of its own, so nothing the app does can disturb the time.

Reads one JSON command a line on stdin, writes one JSON event a line on stdout::

    play    bars, hints, meter, genre, bpm, count_in, chorus, last, at, strips, tweaks, level
    chart   the same, while playing: carries on from bar ``at``, or where it was
    stop    now: false plays an ending first
    tempo   bpm          tweaks  ...        strip   slot, ...       strips  all of them
    level   value        climb   bpm to add every chorus             piano   port name, or "" for none
    remote  on: the lowest key of the piano starts and stops the band

It ends when stdin closes, so it can never outlive the app.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import sys
import threading
import time
from dataclasses import fields
from typing import Any

from .. import live_band
from ..analysis.changes import parse_chord_symbol
from ..engine import band_chart
from ..engine.genres import DEFAULT, GENRES
from ..engine.master_clock import MasterClock
from ..engine.player_window import PlayerWindow
from ..engine.realtime import go_realtime
from ..engine.style_reactive import BarHint, Intent, ReactiveBand, Tweaks
from ..midi import ports
from ..midi.input_listener import MidiInputListener
from .arrange import bar_of
from .mixer import Mixer, Strip, logic_is_running

log = logging.getLogger(__name__)
FRAME_S = 1 / 30                 # how often meters and keys are sent
LOWEST_KEY = 21


class Piano:
    """The player's keyboard: always listened to, passed on to the band when it plays.
    Looks like a listener to ``live_band.play``."""

    port_name = None             # the band need not watch for it: this does
    last_error = None

    def __init__(self, on_event) -> None:
        self.on_event = on_event
        self.wanted: str | None = None           # None: a Nord if there is one, "": none
        self.name = ""
        self._listener: MidiInputListener | None = None
        self._queue: asyncio.Queue = asyncio.Queue()
        self._band: asyncio.Queue | None = None

    async def start(self, loop, band_queue) -> bool:
        self._band = band_queue
        return True

    async def stop(self) -> None:
        self._band = None

    async def pass_on(self) -> None:
        while True:
            ev = await self._queue.get()
            if self._band is not None:
                self._band.put_nowait(ev)
            self.on_event(ev)

    async def watch(self, tell) -> None:
        """Find the piano, and find it again when it is switched off and on."""
        shown = None
        while True:
            names = await asyncio.to_thread(ports.list_inputs)
            names = [n for n in names if "live band" not in n.lower()]
            nord = next((n for n in names if "nord" in n.lower()), "")
            want = nord if self.wanted is None else self.wanted
            if want not in names:
                want = ""
            if want != self.name:
                if self._listener is not None:
                    await self._listener.stop()
                    self._listener = None
                self.name = ""
                if want:
                    listener = MidiInputListener(want)
                    if await listener.start(asyncio.get_running_loop(), self._queue):
                        self._listener, self.name = listener, want
            state = (self.name, tuple(names))
            if state != shown:
                shown = state
                tell(self.name, names)
            await asyncio.sleep(1.5)


class BandProcess:
    def __init__(self) -> None:
        self.out: queue.SimpleQueue = queue.SimpleQueue()
        self.pulses: dict[str, int] = {}
        self.keys: list[list[int]] = []
        self.mixer = Mixer(self._note)
        self.mixer.silent = os.environ.get("BANDBOX_SILENT") == "1"
        self.piano = Piano(self._heard)
        self.window = PlayerWindow(76)
        self.tweaks = Tweaks()
        self.drive = False
        self.climb = 0
        self.remote = False
        self.song: dict[str, Any] = {}
        self.bpm = 120
        self.revision = 0
        self.clock: MasterClock | None = None
        self.band: ReactiveBand | None = None
        self.task: asyncio.Task | None = None
        self._stop: asyncio.Event | None = None
        self.landing = False                     # playing an ending

    # ----- telling the app ------------------------------------------------------------

    def tell(self, ev: str, **data: Any) -> None:
        self.out.put(json.dumps({"ev": ev, **data}))

    def write_out(self) -> None:
        while True:
            line = self.out.get()
            try:
                sys.stdout.write(line + "\n")
                sys.stdout.flush()
            except (OSError, ValueError):
                return

    def _note(self, slot: str, velocity: int) -> None:
        self.pulses[slot] = max(velocity, self.pulses.get(slot, 0))

    def _heard(self, ev: dict) -> None:
        kind = ev.get("kind")
        if kind == "note_on":
            if self.remote and ev["pitch"] == LOWEST_KEY:
                self.tell("remote")
                return
            self.keys.append([ev["pitch"], ev["velocity"]])
        elif kind == "note_off":
            self.keys.append([ev["pitch"], 0])

    async def frames(self) -> None:
        while True:
            await asyncio.sleep(FRAME_S)
            if self.pulses or self.keys:
                self.tell("frame", hits=self.pulses, keys=self.keys)
                self.pulses, self.keys = {}, []

    def on_bar(self, it: Intent) -> None:            # written about a beat before it sounds
        f = it.feel
        self.tell("plan", bar=it.bar_idx, rev=self.revision, heat=round(it.heat, 3), busy=round(it.busy, 3), swing=round(it.swing, 3),
                  bass=it.bass, drums=it.drums, fill=it.fill, ending=it.ending, solo=bool(it.solo), hits=len(it.hits),
                  touch=None if f.loudness is None else round(f.loudness, 1), density=round(f.density, 1),
                  energy=None if f.loudness is None else round(self.window.energy_of(f.loudness), 2))

    def on_bar_start(self, bar: int, *_: Any) -> None:
        clock = self.clock
        if clock is None:
            return
        self.tell("bar", bar=bar, rev=self.revision, at=time.time(), spb=60 / clock.bpm, bpm=clock.bpm, meter=clock.beats_per_bar)
        chorus, lead = self.song.get("chorus") or 1, self.song.get("lead_in") or 0
        if self.climb and (bar - lead) % chorus == chorus - 1:
            self.bpm = max(40, min(320, clock.bpm + self.climb))
            clock.set_bpm(self.bpm)                  # taken up at the barline ahead: the top of the tune

    def on_count_in(self, beat: int, of: int) -> None:
        self.tell("count", beat=beat, of=of, at=time.time(), spb=60 / self.bpm)

    # ----- the band ---------------------------------------------------------------------

    def _chart(self, c: dict) -> band_chart.Chart:
        bars = band_chart._bars(" | ".join(c["bars"]), "chart")
        hints = [BarHint(h["section"], h["start"], h["bass"], h["drums"], h["lift"], parse_chord_symbol(h["home"])) for h in c["hints"]]
        return band_chart.Chart("song", bars, hints, None, c["meter"])

    def _set_tweaks(self, new: dict) -> None:
        self.drive = bool(new.get("drive", self.drive))
        for f in fields(Tweaks):
            if f.name in new and f.name != "drive":
                setattr(self.tweaks, f.name, new[f.name])
        self.tweaks.drive = self.drive or not self.piano.name

    async def play(self, c: dict) -> None:
        await self.halt(now=True)
        chart = self._chart(c)
        genre = GENRES.get(c["genre"], GENRES[DEFAULT])
        self.mixer.set_strips([Strip(**s) for s in c["strips"]])
        self.mixer.set_gain(genre, c.get("level", 0.85))
        problem = self.mixer.open()
        if problem:
            self.tell("problem", text=problem)
            self.tell("stopped", rev=c["rev"])
            return
        self.song, self.bpm = c, int(c["bpm"])
        self.revision = c["rev"]
        self.climb = int(c.get("climb") or 0)
        self._set_tweaks(c["tweaks"])
        self.band = ReactiveBand(self.window, chart.hints, on_bar=self.on_bar, genre=genre, tweaks=self.tweaks, chorus=c["chorus"])
        self._stop, self.landing = asyncio.Event(), False

        def ready(clock: MasterClock) -> None:
            self.clock = clock

        async def run() -> None:
            try:
                await live_band.play(chart, self.mixer, self.piano, self.window, self.band, bpm=self.bpm, count_in=int(c["count_in"]),
                                     max_bars=c.get("last"), stop=self._stop, start_bar=int(c.get("at") or 0),
                                     clock_options={"on_bar_start": self.on_bar_start, "on_count_in": self.on_count_in}, on_clock=ready)
            except Exception as exc:  # noqa: BLE001 - say so, and be ready for the next tune
                log.exception("the band stopped")
                self.tell("problem", text=f"The band stopped: {exc}")
            finally:
                stats = self.clock.stats if self.clock else None
                late = sorted(stats.late_ms) if stats else []
                self.clock = self.band = None
                self.tell("stopped", rev=self.revision, late=round(late[int(0.99 * (len(late) - 1))], 2) if late else None)

        self.task = asyncio.create_task(run())
        self.tell("playing", rev=self.revision)

    def chart(self, c: dict) -> None:
        """New bars, key, style or meter without stopping."""
        if self.clock is None or self.band is None:
            return
        chart = self._chart(c)
        genre = GENRES.get(c["genre"], GENRES[DEFAULT])
        if genre is not self.band.genre:
            self.band.set_genre(genre)
        self.mixer.set_gain(genre, c.get("level", 0.85))
        self.band.set_chart(chart.hints, c["chorus"])
        if "at" not in c:                            # carry on with the bar after this one
            old = self.song["where"]
            c["at"] = bar_of(c, old[self.clock.bar_idx % len(old)] + 1)
        self.song = c
        self.clock.set_chords(bars=chart.bars, beats_per_bar=chart.beats_per_bar)
        self.clock.set_max_bars(c.get("last"))
        self.clock.seek(int(c["at"]))
        self.revision = c["rev"]

    async def halt(self, now: bool) -> None:
        if self.task is None or self.task.done():
            return
        if now or self.landing or self.clock is None:
            self._stop.set()
            await asyncio.wait({self.task}, timeout=3)
        else:
            self.landing = True
            self._land(self.clock)
            self.tell("ending")

    def _land(self, clock: MasterClock) -> None:
        """End on the next bar, or where the tune comes home by itself if that is close."""
        song = self.song
        n = len(song["bars"])
        first = clock.next_unwritten
        for i in range(first, first + 4):
            chord, home = (parse_chord_symbol(x) for x in (song["bars"][i % n].split()[0], song["hints"][i % n]["home"]))
            if chord and home and chord.root == home.root:
                clock.set_max_bars(i + 1)
                return
        clock.finish()

    async def obey(self, c: dict) -> None:
        op = c.pop("op")
        if op == "play":
            await self.play(c)
        elif op == "chart":
            self.chart(c)
        elif op == "stop":
            await self.halt(bool(c.get("now")))
        elif op == "tempo":
            self.bpm = max(40, min(320, int(c["bpm"])))
            if self.clock:
                self.clock.set_bpm(self.bpm)
        elif op == "tweaks":
            self._set_tweaks(c)
        elif op == "strip":
            problem = self.mixer.update(c.pop("slot"), **c)
            if problem:
                self.tell("problem", text=problem)
        elif op == "strips":
            problem = self.mixer.set_strips([Strip(**s) for s in c["strips"]])
            if problem:
                self.tell("problem", text=problem)
        elif op == "level":
            genre = self.band.genre if self.band else None
            if genre:
                self.mixer.set_gain(genre, float(c["value"]))
        elif op == "climb":
            self.climb = int(c["bpm"])
        elif op == "piano":
            self.piano.wanted = c.get("name")
        elif op == "remote":
            self.remote = bool(c["on"])

    # ----- running --------------------------------------------------------------------------

    def _found(self, name: str, names: list[str]) -> None:
        self.tweaks.drive = self.drive or not name
        self.tell("piano", name=name, inputs=names)

    async def look_for_logic(self) -> None:
        was = None
        while True:
            now = await asyncio.to_thread(logic_is_running)
            if now != was:
                was = now
                self.tell("logic", on=now)
            await asyncio.sleep(3)

    async def main(self) -> None:
        loop = asyncio.get_running_loop()
        commands: asyncio.Queue = asyncio.Queue()

        def read() -> None:
            for line in sys.stdin:
                loop.call_soon_threadsafe(commands.put_nowait, line)
            loop.call_soon_threadsafe(commands.put_nowait, None)

        threading.Thread(target=self.write_out, daemon=True).start()
        threading.Thread(target=read, daemon=True).start()
        go_realtime()
        helpers = [asyncio.create_task(x) for x in (self.piano.pass_on(), self.piano.watch(self._found), self.frames(), self.look_for_logic())]
        self.tell("ready")
        while (line := await commands.get()) is not None:
            try:
                await self.obey(json.loads(line))
            except Exception as exc:  # noqa: BLE001 - one bad command must not end the band
                log.exception("command %s", line[:200])
                self.tell("problem", text=f"That did not work: {exc}")
        await self.halt(now=True)
        for t in helpers:
            t.cancel()
        self.mixer.shut_down()


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    # Everything but our own events belongs on stderr.
    asyncio.run(BandProcess().main())


