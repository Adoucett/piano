"""What is on the stand: the song, the style, the mix and every knob, kept in one
place. The app asks for changes; the band process carries them out."""
from __future__ import annotations

import asyncio
import json
import re
import logging
import sys
import time
from collections import deque
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

from .leader import CAP, DIRECTORS, PHRASE, Leader, clean_director
from .talk import Talk
from ..engine.genres import DEFAULT, GENRES
from ..engine.musician import PERSONALITIES, TRIOS, family_of, register
from ..engine.style_reactive import Tweaks
from .arrange import CYCLES, arrange, bar_of
from .mixer import LOGIC_CHANNEL, LOGIC_HAS, SLOTS, Strip, strips_for, usual_volume
from .rig import FIRST, RIG, player_of
from .sessions import SessionLog
from .shadow import Shadow
from .songs import HOME, Library
from .takes import TakeBuffer, save as save_take

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]

# Every knob: lowest, highest value. Others are lists of choices.
RANGES = {"energy": (-0.4, 0.4), "busy": (-0.5, 0.5), "follow": (0, 2), "fills": (0, 2), "answers": (0, 2), "accents": (0, 2),
          "chords": (0.3, 1.7), "loose": (0, 2.5), "lay_back": (-25, 35), "swing": (0.5, 0.75)}
CHOICES = {"bass": ("auto", "two", "broken", "walk", "pedal"), "drums": ("auto", "brushes", "ride", "hats"), "trade": (0, 2, 4, 8)}
STRIP_RANGES = {"volume": (0, 127), "pan": (0, 127), "octave": (-2, 2), "program": (0, 127)}


JAM = ("follow_chords", "motifs", "interplay", "drive")      # everything that makes a jam a jam, in one switch
MODES = ("chart", "jam", "free")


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
        elif k in ("drive", "interplay", "follow_chords", "motifs", "free"):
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
        self.take = TakeBuffer()                 # the last five minutes, playing or not
        self.timing: dict = {}                   # how well the last tune kept time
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
        self.shadow = Shadow(self.tell)          # guesses the tune; can only talk to the page
        self.listen = s.get("listen") is True
        self.leader = Leader(home, self.tell, self._send_tweaks, cap=float(s.get("ai_cap", CAP)))      # advice from a language model, if he wants it
        self.ai = s.get("ai") is True
        self.leader.director = clean_director(s.get("director"))
        self.talk = Talk(self)
        self.reference: dict = {}                # the recording he wants this tune to be like
        self.learned = self._read_learned()      # trios learned from records he chose
        given = s.get("players")                 # slot -> personality; the same people in every style
        self.players = {k: v for k, v in (given if isinstance(given, dict) else {}).items() if k in SLOTS and v in PERSONALITIES[family_of(k)]}
        self.logic_frozen = False                # Logic is open, but its sound hangs
        self.logic_piano = s.get("logic_piano") is not False
        has = s.get("logic_tracks")
        self.logic_tracks = {x for x in (has if isinstance(has, list) else LOGIC_HAS) if x in SLOTS}
        rig = s.get("logic_rig")                 # the instruments "Full Band.logicx" has tracks for
        self.rig = frozenset(x for x in (rig if isinstance(rig, list) else ()) if x in RIG) | FIRST
        self.sessions = SessionLog(home / "sessions", self.tell, on=s.get("record") is not False)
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

    def _read_learned(self) -> dict[str, dict]:
        try:
            got = json.loads((self.home / "trios.json").read_text())
        except (OSError, ValueError):
            return {}
        out = {}
        for k, v in (got.items() if isinstance(got, dict) else ()):
            try:
                register(k, v)
                out[k] = v
            except (KeyError, TypeError, ValueError, AttributeError):
                continue                         # one that is broken must not cost him the others
        return out

    def learn(self, trio: dict) -> str:
        """Keep a trio learned from records, and let the band know it."""
        id_ = "my-" + (re.sub(r"[^a-z0-9]+", "-", trio["name"].lower()).strip("-") or "trio")
        register(id_, trio)
        self.learned[id_] = trio
        self.home.mkdir(parents=True, exist_ok=True)
        new = self.home / "trios.tmp"
        new.write_text(json.dumps(self.learned, indent=1))
        new.replace(self.home / "trios.json")
        self._send("learned", id=id_, trio=trio)
        return id_

    def do_trio(self, c: dict) -> None:
        """A bass player and a drummer who belong together."""
        trio = TRIOS.get(str(c["id"]))
        if trio is None:
            raise ValueError("no such trio")
        self.do_player({"slot": "bass", "who": trio.bass})
        self.do_player({"slot": "drums", "who": trio.drums})

    def _keep(self) -> None:
        """Write the settings, a moment from now: a dragged knob is one change, not fifty."""
        self.settings |= {"tweaks": self.tweaks, "level": self.level, "count_in": self.count_in, "remote": self.remote, "listen": self.listen, "ai": self.ai, "director": self.leader.director,
                          "input": self.input, "players": self.players, "last": self.song["id"],
                          "logic_piano": self.logic_piano, "logic_tracks": sorted(self.logic_tracks), "record": self.sessions.on}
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
                "tweaks": {k: v for k, v in self.tweaks.items() if k != "idea"}, "ai": self.leader.info(), "directors": {k: v[0] for k, v in DIRECTORS.items()}, "director_of": {k: v[1] for k, v in DIRECTORS.items()}, "strips": [asdict(s) for s in self.strips], "players": self.players, "level": self.level,
                "playing": self.playing, "piano": self.piano, "inputs": self.inputs, "input": self.input, "logic": self.logic, "remote": self.remote, "listen": self.listen,
                "mode": self.mode, "logic_piano": self.logic_piano, "logic_frozen": self.logic_frozen, "logic_tracks": sorted(self.logic_tracks), "session": self.sessions.info(),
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
        out = strips_for(GENRES[self.genre], self.logic, self.rig)
        kept = self.settings.get("mix", {}).get(self.genre, {})
        for s in out:
            mine = kept.get(s.slot, {})
            if mine.get("out") == "synth" or mine.get("out") == "logic" and self.logic and self._has_track(s):
                s.out = mine["out"]              # Logic is closed, or has no such track: better the built-in sound than none
                s.volume = usual_volume(GENRES[self.genre], s.slot, s.out)
            for k, v in mine.items():
                if k == "out":
                    continue
                if k in Strip.__dataclass_fields__ and k not in ("slot", "name", "solo"):
                    setattr(s, k, v)
        return out

    def _has_track(self, s: Strip) -> bool:
        return s.slot in self.logic_tracks or self.rig > FIRST and player_of(s.slot, s.program, self.rig) in self.rig

    def do_sound_check(self, c: dict) -> None:
        """Let one instrument in Logic be heard, while nothing else plays."""
        if self.playing != "stopped":
            raise ValueError("stop the band first")
        self._send("sound_check", who=str(c.get("who", "")))

    def do_logic_rig(self, c: dict) -> None:
        """Logic has a track for each of these instruments; from now on they all play there."""
        self.rig = frozenset(x for x in c["who"] if x in RIG) | FIRST
        self.settings["logic_rig"] = sorted(self.rig)
        for mix in self.settings.get("mix", {}).values():        # chosen when there was nothing better
            for mine in mix.values():
                mine.pop("out", None)
        self.strips = self._strips()
        self._send("rig", who=sorted(self.rig))
        self._send("strips", strips=[asdict(s) for s in self.strips])
        self._changed()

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
        self.leader.forget()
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
        if not self.logic_piano:                 # Logic may have been opened, or reopened, since
            self._send("logic_piano", on=False)
        self._send("play", **self._sheet(), bpm=self.bpm, count_in=self.count_in, climb=self.climb, at=at,
                   strips=[asdict(s) for s in self.strips], players=self.players, tweaks=self.tweaks)
        self.leader.forget()
        self.talk.played()
        self._changed(keep=False)

    def do_stop(self, c: dict) -> None:
        self._send("stop", now=bool(c.get("now")) or self.playing in ("ending", "counting"))

    def do_toggle(self, c: dict) -> None:
        (self.do_play if self.playing == "stopped" else self.do_stop)({})

    def do_panic(self, c: dict) -> None:
        """Silence, whatever is going on."""
        self._send("panic")

    def do_save_take(self, c: dict) -> None:
        """Keep the last five minutes. The writing happens elsewhere; nothing stops for it."""
        info = self.take.info()
        if not info["seconds"]:
            self.tell({"type": "problem", "text": "Nothing has been played yet."})
            return
        self._saving = asyncio.create_task(self._save_take(self.take.snapshot(), self.song["title"], info))

    async def _save_take(self, snapshot: dict, title: str, info: dict) -> None:
        try:
            path = await asyncio.to_thread(save_take, snapshot, self.home / "takes", title)
        except Exception as exc:  # noqa: BLE001 - it is still in memory: say so
            log.exception("saving a take")
            self.tell({"type": "problem", "text": f"The take could not be saved: {exc}. It is still in memory, try again."})
            return
        self.tell({"type": "take", "path": str(path), **info})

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
        self._send_tweaks()
        self._changed()

    @property
    def mode(self) -> str:
        return "chart" if not self.tweaks["follow_chords"] else "free" if self.tweaks["free"] else "jam"

    def do_mode(self, c: dict) -> None:
        """One switch: play the chart, jam on the tune, or jam with no chart at all."""
        to = c.get("to")
        if to not in MODES:
            raise ValueError("no such way of playing")
        if to != "chart" and self.mode == "chart":
            self.settings["before_jam"] = {k: self.tweaks[k] for k in JAM if k != "follow_chords"}
        if to == "chart":
            if self.mode != "chart":
                self.tweaks |= clean_tweaks(self.settings.get("before_jam", {}))
            self.tweaks |= {"follow_chords": False, "free": False}
        else:
            self.tweaks |= {k: True for k in JAM} | {"free": to == "free"}
        self._send_tweaks()
        self._changed()

    def do_reset_tweaks(self, c: dict) -> None:
        """The knobs go back to the middle; whether this is a jam stays as it is."""
        self.tweaks = asdict(Tweaks()) | ({k: self.tweaks[k] for k in (*JAM, "free")} if self.mode != "chart" else {})
        self._send_tweaks()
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
            elif k == "out" and v == "logic" and not self._has_track(strip):
                self.tell({"type": "no_track", "slot": strip.slot, "name": strip.name, "channel": LOGIC_CHANNEL[strip.slot] + 1})
            elif k == "out" and v in ("synth", "logic"):
                change[k] = v
        for k, v in change.items():
            setattr(strip, k, v)
        kept = self.settings.setdefault("mix", {}).setdefault(self.genre, {}).setdefault(strip.slot, {})
        kept |= {k: v for k, v in change.items() if k != "solo"}
        if "out" in change and "volume" not in kept:     # Logic has a balance of its own
            strip.volume = change["volume"] = usual_volume(GENRES[self.genre], strip.slot, strip.out)
        if change:
            self._send("strip", slot=strip.slot, **change)
        self._changed()

    def do_logic_track(self, c: dict) -> None:
        """He says there is a track for this player in Logic (or not any more), and it plays there."""
        slot, on = str(c["slot"]), bool(c.get("on", True))
        if slot not in SLOTS:
            raise ValueError("no such player")
        (self.logic_tracks.add if on else self.logic_tracks.discard)(slot)
        self.do_strip({"slot": slot, "set": {"out": "logic" if on and self.logic else "synth"}})
        self._changed()

    def do_outs(self, c: dict) -> None:
        """Everybody to the built-in sounds, or everybody Logic has a track for to Logic."""
        to = c.get("to")
        if to not in ("synth", "logic"):
            raise ValueError("no such output")
        kept = self.settings.setdefault("mix", {}).setdefault(self.genre, {})
        for s in self.strips:
            out = "logic" if to == "logic" and self.logic and self._has_track(s) else "synth"
            mine = kept.setdefault(s.slot, {})
            mine["out"] = out
            if s.out != out:
                s.out = out
                s.volume = mine.get("volume", usual_volume(GENRES[self.genre], s.slot, out))
        self._send("strips", strips=[asdict(s) for s in self.strips])
        self._changed()

    def do_logic_piano(self, c: dict) -> None:
        """The piano in Logic, which the Nord plays by itself: heard, or only the Nord's own sound."""
        self.logic_piano = bool(c["on"])
        self._send("logic_piano", on=self.logic_piano)
        self._changed()

    def do_record(self, c: dict) -> None:
        self.sessions.switch(bool(c["on"]))
        self._changed()

    def do_player(self, c: dict) -> None:
        slot, who = str(c["slot"]), str(c["who"])
        if slot not in SLOTS or who not in PERSONALITIES[family_of(slot)]:
            raise ValueError("no such player")
        self.players[slot] = who
        self._send("player", slot=slot, who=who)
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

    def _send_tweaks(self) -> None:
        """His knobs, with the AI's advice and whatever is being built on top."""
        over = self.leader.over(self.tweaks)
        over["energy"] += self.talk.lift
        self._send("tweaks", **self.tweaks | clean_tweaks(over) | {"idea": self.leader.idea})

    def do_talk(self, c: dict) -> None:
        """Something he typed to the band. It goes to Google's Gemini with the settings and what he has been playing."""
        self.talk.ask(str(c.get("text", "")))

    def do_undo_talk(self, c: dict) -> None:
        self.talk.take_back()

    def do_director(self, c: dict) -> None:
        """How forward the AI may be: one of the characters, or dial by dial."""
        if c.get("id") in DIRECTORS:
            self.leader.director = dict(zip(self.leader.director, DIRECTORS[c["id"]][1]))
        self.leader.director = clean_director(self.leader.director | dict(c.get("set") or {}))
        self._changed()

    def do_ai(self, c: dict) -> None:
        """The AI bandleader. Everything he plays goes to Google every eight bars."""
        self.ai = bool(c["on"])
        if self.ai:
            self.leader.start()
        else:
            self._dismissing = asyncio.create_task(self.leader.stop())
            self.leader.on = False
        self._changed()

    def _about(self, bar: int, plan: dict) -> dict:
        """The tune, for somebody who cannot see the page."""
        n, i = len(plan["bars"]), bar % len(plan["bars"])
        ahead = [plan["bars"][(i + k) % n] for k in range(PHRASE + 4)]
        g = GENRES[self.genre]
        like = {"play_it_in_the_manner_of": self.reference["what"]} if self.reference.get("song") == self.song["id"] else {}
        return {**like, "lead_in": plan["lead_in"], "own_groove": g.family != "Jazz" or bool(g.bass or g.drums), "tune": self.song["title"], "style": GENRES[self.genre].name, "tempo": self.bpm, "beats_in_a_bar": plan["meter"],
                "chorus": max(0, bar - plan["lead_in"]) // plan["chorus"] + 1, "bars_in_a_chorus": plan["chorus"],
                "mode": {"chart": "playing the chart", "jam": "he may leave the chart", "free": "free, no chart"}[self.mode],
                "chords_coming": ahead if self.mode != "free" else []}

    def do_listen(self, c: dict) -> None:
        self.listen = bool(c["on"])
        if self.listen:
            self.shadow.start()
        else:
            self._quieting = asyncio.create_task(self.shadow.stop())
        self._changed()

    def do_load_guess(self, c: dict) -> None:
        """Put a guessed tune on the stand in the guessed key. Only while nothing plays,
        and it never starts anything."""
        if self.playing != "stopped":
            self.tell({"type": "problem", "text": "Stop the band first. A guess never changes the tune while it plays."})
            return
        self.do_load({"id": c["id"]})
        self.do_shift({"by": int(c.get("shift") or 0)})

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
        self._tasks = [asyncio.create_task(self._run_band()), asyncio.create_task(self._watch_session())]
        self.sessions.recover()
        if self.listen:
            self.shadow.start()
        if self.ai and not self.silent:
            self.leader.start()

    async def close(self) -> None:
        self._closing = True
        await self.shadow.stop()
        await self.leader.stop()
        await self.talk.close()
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
        await asyncio.to_thread(self.sessions.close)

    async def _watch_session(self) -> None:
        while True:
            await asyncio.sleep(5)
            self.sessions.tick(self.playing != "stopped")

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
            self._send("rig", who=sorted(self.rig))
            for id_, trio in self.learned.items():
                self._send("learned", id=id_, trio=trio)
            if not self.logic_piano:
                self._send("logic_piano", on=False)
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
        if kind == "rec":
            self.take.add(e["items"])
            self.leader.hearing.add(e["items"])
            self.sessions.add(e["items"], self.song["title"])
            if self.shadow.on:
                self.shadow.hear(e["items"])
        elif kind == "frame":
            self.tell({"type": "frame", "hits": e["hits"], "keys": e["keys"]})
        elif kind == "bar":
            plan = self.plans.get(e["rev"])
            if plan is None:
                return
            n = len(plan["bars"])
            i = e["bar"] % n
            self.at = {"rev": e["rev"], "n": e["bar"], "bar": plan["where"][i], "printed": plan["keys"][i], "chorus": max(0, e["bar"] - plan["lead_in"]) // plan["chorus"] + 1,
                       "ending": plan["last"] is not None and e["bar"] >= n, "at": e["at"], "spb": e["spb"], "bpm": e["bpm"], "meter": e["meter"]}
            if e["bpm"] != self.bpm and self.climb:
                self.bpm = e["bpm"]
            if self.playing == "counting":
                self.playing = "playing"
                self._changed(keep=False)
            self.tell({"type": "bar", **self.at})
            if self.playing == "playing":
                self.leader.bar(e["bar"] - plan["lead_in"], self._about(e["bar"], plan))
                self.talk.bar(e["bar"] - plan["lead_in"])
        elif kind == "plan":
            self.leader.plan(e)
            self.talk.plan(e)
            self.tell({"type": "plan", **{k: v for k, v in e.items() if k not in ("ev", "said", "rests", "spots")}})
        elif kind == "count":
            self.tell({"type": "count", **{k: v for k, v in e.items() if k != "ev"}})
        elif kind == "ending":
            self.playing = "ending"
            self._changed(keep=False)
        elif kind == "stopped":
            self.timing = e.get("timing") or self.timing
            if e["rev"] == self.revision:        # not the tune before this one, making way
                self.playing, self.at = "stopped", None
                self.leader.forget()
                self.talk.stopped()
                self._changed(keep=False)
        elif kind == "playing":
            self.playing = "counting" if self.count_in else "playing"
        elif kind == "remote":
            self.do_toggle({})
        elif kind == "piano":
            self.piano, self.inputs = e["name"], e["inputs"]
            self._changed(keep=False)
        elif kind == "logic":
            self.logic, self.logic_frozen = e["on"], bool(e.get("frozen"))
            if self.logic and not self.logic_piano:
                self._send("logic_piano", on=False)
            if self.playing == "stopped" and self.mix_logic != self.logic:
                self.strips = self._strips()
            self._changed(keep=False)
        elif kind == "problem":
            self.tell({"type": "problem", "text": e["text"]})


__all__ = ["CHOICES", "MODES", "RANGES", "Studio"]
