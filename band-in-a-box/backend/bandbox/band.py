"""The band, in a process of its own, so nothing the app does can disturb the time.

Reads one JSON command a line on stdin, writes one JSON event a line on stdout::

    play    bars, hints, meter, genre, bpm, count_in, chorus, last, at, strips, tweaks, level
    chart   the same, while playing: carries on from bar ``at``, or where it was
    stop    now: false plays an ending first
    tempo   bpm          tweaks  ...        strip   slot, ...       strips  all of them
    level   value        climb   bpm to add every chorus             piano   port name, or "" for none
    player  slot, who: the personality of one musician (``play`` takes them all, as ``players``)
    learned id, trio: a trio learned from records, so that ``player`` can name it
    logic_piano  on: whether the piano inside Logic, which the Nord plays directly, is heard
    remote  on: the lowest key of the piano starts and stops the band
    panic   silence at once, whatever is going on

Two kinds of things go out. What is only for show (``frame``, ``plan``) is left
out when the app falls behind. What is recorded (``rec``) never is, short of
running out of room, and then the recording says so.

It ends when stdin closes, so it can never outlive the app.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import platform
import queue
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import fields
from pathlib import Path
from typing import Any

from .. import live_band
from ..analysis.changes import parse_chord_symbol
from ..engine import band_chart
from ..engine.genres import DEFAULT, GENRES
from ..engine.master_clock import MasterClock
from ..engine.musician import personality, register
from ..engine.player_window import PlayerWindow
from ..engine.realtime import go_realtime
from ..engine.style_reactive import BarHint, Intent, ReactiveBand, Tweaks
from ..midi import ports
from ..midi.input_listener import MidiInputListener
from .arrange import bar_of
from .mixer import Mixer, Strip, logic_cpu, logic_is_running
from .telling import Teller

log = logging.getLogger(__name__)
FRAME_S = 1 / 30                 # how often meters and keys are sent
LOWEST_KEY = 21
BEHIND = 200                     # messages waiting for the app before show ones are left out
ROOM = 200_000                   # recorded items kept while the app does not take them: many minutes
FROZEN = 220                     # percent of a processor: Logic plays the whole band on about 50
BATCH = 2000                     # recorded items in one message: a line must stay readable


# macOS tells only the thread that asked first about keyboards that come and go. So one thread asks, always.
_midi = ThreadPoolExecutor(1, thread_name_prefix="midi")


async def _ask_midi(question: Any) -> Any:
    return await asyncio.get_running_loop().run_in_executor(_midi, question)


class Recorder:
    """Everything worth keeping, numbered and stamped here, sent on in batches."""

    def __init__(self, room: int = ROOM) -> None:
        self.now = time.perf_counter
        self.items: list[dict] = []
        self.room, self._n, self._lost = room, 0, 0

    def __call__(self, k: str, t: float | None = None, **data: Any) -> None:
        n, self._n = self._n, self._n + 1        # a lost one leaves a gap in the numbers
        if len(self.items) >= self.room:
            self._lost += 1
            return
        self.items.append({"n": n, "k": k, "t": self.now() if t is None else t, **data})

    def take(self) -> list[dict]:
        out, self.items = self.items[:BATCH], self.items[BATCH:]
        if self._lost:                           # there is room again
            lost, self._lost = self._lost, 0
            self("lost", count=lost)
        return out


def _code_version() -> str:
    """Which code played: takes are only repeated note for note by the same."""
    here = Path(__file__).resolve().parents[1]
    files = sorted([*(here / "engine").glob("*.py"), *(here / "bandbox").glob("*.py")])
    return hashlib.sha1(b"".join(f.read_bytes() for f in files)).hexdigest()[:12]


class Piano:
    """The player's keyboard: always listened to, passed on to the band when it plays.
    Looks like a listener to ``live_band.play``."""

    port_name = None             # the band need not watch for it: this does
    last_error = None

    def __init__(self, on_event) -> None:
        self.on_event = on_event
        self._down: dict[int, float] = {}        # what is held, so a band that comes in knows
        self._pedal = False
        self.now = time.perf_counter
        self.wanted: str | None = None           # None: a Nord if there is one, "": none
        self.name = ""
        self._listener: MidiInputListener | None = None
        self._queue: asyncio.Queue = asyncio.Queue()
        self._band: asyncio.Queue | None = None

    async def start(self, loop, band_queue) -> bool:
        self._band = band_queue
        if self._down or self._pedal:
            band_queue.put_nowait({"kind": "state", "t_perf": self.now(), "keys": dict(self._down), "pedal": self._pedal})
        return True

    async def stop(self) -> None:
        self._band = None

    async def pass_on(self) -> None:
        while True:
            self.hand_on(await self._queue.get())

    def hand_on(self, ev: dict) -> None:
        kind = ev["kind"]
        if kind == "note_on":
            self._down[ev["pitch"]] = ev["t_perf"]
        elif kind == "note_off":
            self._down.pop(ev["pitch"], None)
        elif kind == "sustain":
            self._pedal = ev["pressed"]
        if self._band is not None:
            self._band.put_nowait(ev)
        self.on_event(ev | {"keys": list(self._down)} if kind == "gone" else ev)
        if kind == "gone":
            self._down.clear()
            self._pedal = False

    async def watch(self, tell) -> None:
        """Find the piano, and find it again when it is switched off and on."""
        shown = None
        while True:
            names = await _ask_midi(ports.list_inputs)
            names = [n for n in names if "live band" not in n.lower()]
            nord = next((n for n in names if "nord" in n.lower()), "")
            want = nord if self.wanted is None else self.wanted
            if want not in names:
                want = ""
            if want != self.name:
                if self._listener is not None:
                    await self._listener.stop()
                    self._listener = None
                    self._queue.put_nowait({"kind": "gone", "t_perf": self.now()})
                self.name = ""
                if want:
                    listener = MidiInputListener(want, keep_raw=True)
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
        self.rec = Recorder()
        self.mixer = Mixer(self._note)
        self._check: asyncio.Task | None = None  # an instrument being tried in Logic
        self.mixer.on_sent = self._sent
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
        self.teller = Teller()

    # ----- telling the app ------------------------------------------------------------

    def tell(self, ev: str, **data: Any) -> None:
        self.out.put({"ev": ev, **data})         # made into text by the thread that writes it

    def show(self, ev: str, **data: Any) -> bool:
        """Only to look at: better late never than late."""
        if self.out.qsize() < BEHIND:
            self.tell(ev, **data)
            return True
        return False

    def write_out(self) -> None:
        while True:
            message = self.out.get()
            if message is None:
                return
            try:
                sys.stdout.write(json.dumps(message) + "\n")
                sys.stdout.flush()
            except (OSError, ValueError):
                return

    def _note(self, slot: str, velocity: int) -> None:
        self.pulses[slot] = max(velocity, self.pulses.get(slot, 0))

    def _sent(self, what: str, slot: str, pitch: int, velocity: int, where: tuple[str, int, int] | None) -> None:
        """What really left for Logic or the built-in sounds, or was muted on the way."""
        uid = self.clock.sounding_uid if self.clock else 0
        if where is None:
            self.rec("dropped", id=uid, why="muted")
        elif what == "on":
            self.rec("on", slot=slot, pitch=pitch, vel=velocity, out=where[0], ch=where[1], key=where[2], id=uid or None)
        else:
            self.rec("off", slot=slot, pitch=pitch, out=where[0], ch=where[1], key=where[2])

    def _traced(self, kind: str, **data: Any) -> None:
        self.rec(kind, **data, **({"rev": self.revision} if kind == "bar" else {}))

    def _heard(self, ev: dict) -> None:
        kind = ev.get("kind")
        if "raw" in ev:
            self.rec("in", ev["t_perf"], raw=ev["raw"])
        elif kind == "gone":
            self.rec("in_lost", ev["t_perf"])
            self.keys += [[p, 0] for p in ev["keys"]]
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
            self.flush()
            if self.pulses or self.keys:
                if self.show("frame", hits=self.pulses, keys=self.keys):
                    self.pulses, self.keys = {}, []
                else:                                # a key let go of must not stay lit
                    self.keys = [[p, v] for p, v in dict(self.keys).items()]

    def flush(self) -> None:
        while self.rec.items and self.out.qsize() < 10 * BEHIND:
            self.tell("rec", items=self.rec.take())

    def on_bar(self, it: Intent) -> None:            # written about a beat before it sounds
        f, band = it.feel, self.band
        people, chords, along, away = {}, [], "", False
        if band is not None:
            try:                                     # words for the page must never cost a bar of music
                people, along = self.teller.people(band, it), self.teller.band(it)
                chords = band.chords_of(it.bar_idx)
                bars = self.song.get("bars") or [""]
                away = bool(chords) and chords != bars[it.bar_idx % len(bars)].split()
            except Exception:  # noqa: BLE001
                log.exception("telling")
        self.show("plan", bar=it.bar_idx, people=people, along=along, chords=chords, away=away, rev=self.revision,
                  heat=round(it.heat, 3), busy=round(it.busy, 3), swing=round(it.swing, 3),
                  bass=it.bass, drums=it.drums, fill=it.fill, ending=it.ending, solo=bool(it.solo), hits=len(it.hits), heard=it.heard, idea=it.idea,
                  said=[list(x) for x in (band.said if band else ())], rests=round(min(99.0, band.rests), 1) if band else 99.0, spots=sorted(it.his_spots),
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
        self.mixer.reopen()
        problem = self.mixer.open()
        if problem:
            self.rec("stopped")
            self.tell("problem", text=problem)
            self.tell("stopped", rev=c["rev"])
            return
        self.song, self.bpm = c, int(c["bpm"])
        self.revision = c["rev"]
        self.climb = int(c.get("climb") or 0)
        self._set_tweaks(c["tweaks"])
        self.band = ReactiveBand(self.window, chart.hints, on_bar=self.on_bar, genre=genre, tweaks=self.tweaks, chorus=c["chorus"], seed=c["seed"],
                                 personalities={slot: personality(slot, who) for slot, who in c.get("players", {}).items()},
                                 present=self.mixer.present)
        self._stop, self.landing, self.teller = asyncio.Event(), False, Teller()

        def ready(clock: MasterClock) -> None:
            self.clock = clock

        async def run() -> None:
            try:
                await live_band.play(chart, self.mixer, self.piano, self.window, self.band, bpm=self.bpm, count_in=int(c["count_in"]),
                                     max_bars=c.get("last"), stop=self._stop, start_bar=int(c.get("at") or 0),
                                     clock_options={"on_bar_start": self.on_bar_start, "on_count_in": self.on_count_in, "trace": self._traced}, on_clock=ready)
            except Exception as exc:  # noqa: BLE001 - say so, and be ready for the next tune
                log.exception("the band stopped")
                self.tell("problem", text=f"The band stopped: {exc}")
            finally:
                timing = self.clock.stats.summary() if self.clock else {}
                self.clock = self.band = None
                self.rec("stopped", timing=timing)
                self.tell("stopped", rev=self.revision, late=timing.get("late_p99"), timing=timing)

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
        if self.landing:                             # still on its way to an ending
            self._land(self.clock)

    async def panic(self) -> None:
        self.mixer.panic()
        self.rec("panic")
        await self.halt(now=True)
        self.mixer.panic()                           # and what slipped out while stopping

    async def _sound_check(self, who: str) -> None:
        problem = await self.mixer.sound_check(who)
        if problem:
            self.tell("problem", text=problem)

    async def _prepare(self, outs: set[str]) -> str | None:
        """Open an output without holding up the beat."""
        if self.mixer.silent or self.clock is None:
            return None
        return await asyncio.to_thread(self.mixer.prepare, outs)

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
        op = c["op"]
        if op == "play":
            c.setdefault("seed", random.SystemRandom().getrandbits(32))
        self.rec("cmd", c=dict(c))
        del c["op"]
        if op == "panic":
            await self.panic()
        elif op == "play":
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
        elif op == "player":
            if self.band:                            # otherwise the next "play" brings it
                self.band.set_personality(c["slot"], personality(c["slot"], c["who"]))
        elif op == "learned":                        # a trio learned from records: known from now on
            register(c["id"], c["trio"])
        elif op == "strip":
            problem = await self._prepare({c["out"]}) if "out" in c else None
            problem = self.mixer.update(c.pop("slot"), **c) or problem
            if problem:
                self.tell("problem", text=problem)
        elif op == "strips":
            await self._prepare({s["out"] for s in c["strips"]})
            problem = self.mixer.set_strips([Strip(**s) for s in c["strips"]])
            if problem:
                self.tell("problem", text=problem)
        elif op == "level":
            genre = self.band.genre if self.band else None
            if genre:
                self.mixer.set_gain(genre, float(c["value"]))
        elif op == "rig":
            problem = self.mixer.set_rig(c["who"])
            if problem:
                self.tell("problem", text=problem)
        elif op == "sound_check":
            if self.task is None or self.task.done():
                if self._check is not None:
                    self._check.cancel()
                self._check = asyncio.create_task(self._sound_check(str(c.get("who", ""))))
        elif op == "logic_piano":
            problem = self.mixer.set_logic_piano(bool(c["on"]))
            if problem:
                self.tell("problem", text=problem)
        elif op == "climb":
            self.climb = int(c["bpm"])
        elif op == "piano":
            self.piano.wanted = c.get("name")
        elif op == "remote":
            self.remote = bool(c["on"])

    # ----- running --------------------------------------------------------------------------

    def _found(self, name: str, names: list[str]) -> None:
        self.tweaks.drive = self.drive or not name
        if name:
            self.rec("in_open", name=name)
        self.tell("piano", name=name, inputs=names)

    async def look_for_logic(self) -> None:
        """Is Logic open, and is it still alive? Its sound can hang while the program looks
        fine: then it burns several processors for nothing and stays silent."""
        was, hot = None, 0
        while True:
            now = await _ask_midi(logic_is_running)
            hot = hot + 1 if now and await asyncio.to_thread(logic_cpu) > FROZEN else 0
            if (now, hot >= 4) != was:
                was = (now, hot >= 4)
                self.tell("logic", on=now, frozen=hot >= 4)
            if now:
                self.mixer.remind_logic()
            await asyncio.sleep(3)

    async def main(self) -> None:
        loop = asyncio.get_running_loop()
        commands: asyncio.Queue = asyncio.Queue()

        def read() -> None:
            for line in sys.stdin:
                if '"op": "panic"' in line:          # ahead of anything still waiting its turn
                    loop.call_soon_threadsafe(self.mixer.panic)
                loop.call_soon_threadsafe(commands.put_nowait, line)
            loop.call_soon_threadsafe(commands.put_nowait, None)

        writer = threading.Thread(target=self.write_out, daemon=True)
        writer.start()
        threading.Thread(target=read, daemon=True).start()
        self.rec("epoch", wall=time.time(), code=_code_version(), python=platform.python_version(), silent=self.mixer.silent)
        realtime = go_realtime()
        helpers = [asyncio.create_task(x) for x in (self.piano.pass_on(), self.piano.watch(self._found), self.frames(), self.look_for_logic())]
        self.tell("ready", realtime=realtime)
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
        self.flush()
        self.out.put(None)
        await asyncio.to_thread(writer.join, 1.0)


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    # Everything but our own events belongs on stderr.
    asyncio.run(BandProcess().main())


