"""Talk to the Band: he types what he wants, a language model proposes, and this checks
every bit of it and presses the same buttons he has. While the band plays, changes wait
for the next four bars. Nothing here is near the clock or the MIDI."""
from __future__ import annotations

import asyncio
import difflib
import json
import logging
import math
import re
import sys
import time
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

from ..director.gemini import clean_idea
from ..engine.genres import GENRES
from ..engine.ideas import WITH_FIGURE
from ..engine.musician import PERSONALITIES, TRIOS
from .hearing import name
from .leader import DIALS
from .playalong import melody_in_beats, swing
from .recording import lay

if TYPE_CHECKING:
    from .studio import Studio

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
WAIT_S = 20
NOTES = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
SAME = {"C#": "Db", "D#": "Eb", "F#": "Gb", "G#": "Ab", "A#": "Bb", "Cb": "B", "B#": "C", "E#": "F", "Fb": "E"}
COMMON = frozenset("a an and the of in on to by for me my i want now ok okay lets let play some something like with it is trio band jazz tune song version style go do can you".split())


def _words(s: str) -> list[str]:
    return re.sub(r"[^a-z0-9 ]+", " ", s.lower().replace("'", "").replace("’", "")).split()


def find(rows: list, text: str, most: int = 12) -> list[list]:
    """The tunes whose names are in what he said, best first. Forgives typing."""
    said = _words(text)
    whole = f" {' '.join(said)} "
    said_set = {w for w in said if w not in COMMON}
    out = []
    for r in rows:
        title, by = _words(r[1]), set(_words(r[2] or "")) - COMMON
        if not title:
            continue
        real = [w for w in title if w not in COMMON] or title
        hit = sum(1.0 if w in said_set or w in said and w in COMMON else 0.8 if len(w) > 4 and difflib.get_close_matches(w, said_set, 1, 0.8) else 0.0 for w in real) / len(real)
        score = hit * (1 + 0.15 * len(real)) + (1.0 if f" {' '.join(title)} " in whole else 0) + 0.5 * bool(by & said_set)
        if hit >= 0.6 or by & said_set:
            out.append((score, r))
    return [r for _, r in sorted(out, key=lambda x: -x[0])[:most]]


LINK = re.compile(r"(?:https?://|www\.|youtu\.be/|youtube\.com/)\S+", re.I)


def video_of(url: str) -> str | None:
    """The plain address of a YouTube video, whatever else hangs on the link."""
    m = re.search(r"(?:v=|youtu\.be/|/shorts/|/live/|/embed/)([\w-]{11})", url) if re.search(r"youtu\.?be", url) else None
    return f"https://www.youtube.com/watch?v={m[1]}" if m else None


class Talk:
    def __init__(self, studio: "Studio") -> None:
        self.s = studio
        self.file = studio.home / "setups.json"
        try:
            got = json.loads(self.file.read_text())
            self.kept = {"saved": dict(got["saved"]), "played": list(got["played"]), "tastes": [str(t) for t in got["tastes"]]}
        except (OSError, ValueError, KeyError, TypeError):
            self.kept = {"saved": {}, "played": [], "tastes": []}
        self.said: deque[dict] = deque(maxlen=40)        # the conversation, as on the page
        self.undo: list[dict] = []
        self.lately: deque[tuple[float, str]] = deque(maxlen=60)
        self.waiting: list[tuple[dict, str]] = []        # for the next four bars
        self.last_link: str | None = None
        self.lift = 0.0
        self._build: tuple[float, float, float] | None = None
        self._task: asyncio.Task | None = None

    # ----- setups, to go back to ---------------------------------------------------------------

    def setup(self) -> dict:
        s = self.s
        return {"song": s.song["id"], "title": s.song["title"], "genre": s.genre, "bpm": s.bpm, "shift": s.shift, "players": dict(s.players),
                "tweaks": {k: v for k, v in s.tweaks.items() if k != "idea"}, "director": dict(s.leader.director), "strips": {x.slot: [x.on, x.volume] for x in s.strips}}

    def played(self) -> None:
        """He started the band: this is a setup worth finding again."""
        now, all_ = self.setup(), self.kept["played"]
        if all_ and all_[-1]["setup"] == now:
            all_[-1]["at"] = time.time()
        else:
            all_.append({"at": time.time(), "setup": now})
        del all_[:-60]
        self._write()

    def _write(self) -> None:
        self.s.home.mkdir(parents=True, exist_ok=True)
        new = self.file.with_suffix(".tmp")
        new.write_text(json.dumps(self.kept, indent=1))
        new.replace(self.file)

    def _setups(self) -> list[dict]:
        said = lambda t: time.strftime("%A %d %B %H:%M", time.localtime(t))
        row = lambda i, when, x: {"id": i, "when": when, "tune": x["title"], "style": x["genre"], "tempo": x["bpm"], "players": x["players"]}
        return [row(f"saved:{k}", "saved", v) for k, v in self.kept["saved"].items()] + \
               [row(f"played:{round(p['at'])}", said(p["at"]), p["setup"]) for p in self.kept["played"][-15:]]

    def back(self, x: dict) -> None:
        """Everything as it was in that setup."""
        s = self.s
        if x["song"] != s.song["id"]:
            s.do_load({"id": x["song"]})
        if x["genre"] != s.genre:
            s.do_genre({"id": x["genre"]})
        if x["bpm"] != s.bpm:
            s.do_tempo({"bpm": x["bpm"]})
        if x["shift"] != s.shift:
            s.do_shift({"by": x["shift"]})
        for slot in ("bass", "drums", *x["players"]):
            who = x["players"].get(slot, "neutral")
            if who != s.players.get(slot, "neutral"):
                s.do_player({"slot": slot, "who": who})
        s.do_tweak({"set": x["tweaks"]})
        s.do_director({"set": x.get("director", {})})
        for strip in list(s.strips):
            was = x["strips"].get(strip.slot)
            if was and was != [strip.on, strip.volume]:
                s.do_strip({"slot": strip.slot, "set": {"on": was[0], "volume": was[1]}})

    # ----- the conversation -----------------------------------------------------------------------

    def line(self, who: str, text: str, **more: Any) -> None:
        m = {"who": who, "text": text, "at": round(time.time()), **more}
        self.said.append(m)
        self.s.tell({"type": "talk", "line": m})

    def ask(self, text: str) -> None:
        text = " ".join(text.split())[:600]
        if not text:
            return
        if self._task and not self._task.done():
            self.s.tell({"type": "problem", "text": "One moment, the band is still working on the last one."})
            return
        self.line("you", text)
        if re.fullmatch(r"(undo|undo that|go back|put it back)[.!]?", text.lower()):       # needs nobody's help
            self.take_back()
            return
        if re.fullmatch(r"(stop|stop playing|stop the band)[.!]?", text.lower()):
            self.s.do_stop({})
            return
        link = LINK.search(text)
        self._task = asyncio.create_task(self._link(link[0], text) if link else self._answer(text))

    async def _answer(self, text: str) -> None:
        self.s.tell({"type": "talking", "on": True})
        try:
            before = next((m["text"] for m in reversed(list(self.said)[:-1]) if m["who"] == "you"), "")
            found = self._find(text) or self._find(f"{text} {before}")
            got = await self._model(self.context(text, found))
            wanted = str(got.get("search") or "")
            if wanted and not self._known(got.get("song_id"), found):
                more = self._find(wanted)
                got = await self._model(self.context(text, more) | {"you_searched_for": wanted, "note": "This was the search. Do not search again."})
                found = more
            self.take(got, found)
        except PermissionError as exc:
            self.line("band", str(exc), trouble=True)
        except Exception as exc:  # noqa: BLE001
            log.exception("talking to the band")
            self.line("band", f"That did not work ({type(exc).__name__}). Nothing was changed.", trouble=True)
        finally:
            self.s.tell({"type": "talking", "on": False})

    async def _link(self, url: str, text: str) -> None:
        """A recording he wants to play along the lines of: which tune, how fast, which key, what feel."""
        s, video = self.s, video_of(url)
        url = video or (url if "://" in url else f"https://{url}")
        s.tell({"type": "talking", "on": True, "text": "Listening"})
        try:
            if urlparse(url).hostname in (None, "localhost", "127.0.0.1", "0.0.0.0", "::1"):
                raise PermissionError("That is not a link to a recording.")
            named: asyncio.Future = asyncio.get_running_loop().create_future()
            listening = asyncio.create_task(self._listen(url, named))
            try:
                await asyncio.wait({named, listening}, return_when=asyncio.FIRST_COMPLETED)
                title = named.result() if named.done() else ""
                ears: dict = {}
                if video:
                    try:
                        ears = await self._model({"video": video, "title": title}, 45)
                    except (PermissionError, ValueError, asyncio.TimeoutError) as exc:      # the measuring is enough to go on
                        log.warning("Gemini did not hear the link: %s", exc)
                heard = await listening
            finally:
                listening.cancel()
                await asyncio.gather(listening, return_exceptions=True)
            rest = LINK.sub(" ", text).strip()
            found = self._find(title)
            sure = next((r for r in found if f" {' '.join(_words(r[1]))} " in f" {' '.join(_words(title))} "), None)
            if sure is None and ears.get("song"):
                found = (self._find(str(ears["song"])) + found)[:12]
            facts = {"title": title, "ears": ears, "measured": {k: heard.get(k) for k in ("bpm", "key", "minor", "meter", "swing")}}
            try:
                got = await self._model(self.context(rest or "Set the band up so that I can play this.", found) | {"recording": facts})
            except (PermissionError, ValueError, asyncio.TimeoutError) as exc:
                got = {"say": f"I set the tune, key and tempo from the recording. The style is a guess: {exc}"}
            self.take(self.match(got, found, sure, heard, ears), found)
            what: dict = {k: v for k, v in ears.items() if k != "song"}
            id_ = sure[0] if sure else self.last_link
            laid = lay(s.library.get(id_)["bars"], heard["bars"]) if id_ else None
            if laid and laid.alike >= 0.45:      # the tune itself, for the AI to quote from: one bar a row, in the key it is played in
                rows: dict[int, list[str]] = {}
                for q, p, _ in melody_in_beats(heard, laid):
                    rows.setdefault(int(q // heard["meter"]), []).append(f"{q % heard['meter']:.1f} {name(p)}")
                what["melody_as_heard_not_all_right"] = [{"chart_bar": laid.path[b] + 1, "notes": n} for b, n in sorted(rows.items())[:24] if b < len(laid.path)]
            s.reference = {"song": id_, "what": what} if id_ else {}
        except PermissionError as exc:
            self.line("band", str(exc), trouble=True)
        except Exception as exc:  # noqa: BLE001
            log.exception("a link")
            self.line("band", f"That link did not work ({type(exc).__name__}). Nothing was changed.", trouble=True)
        finally:
            s.tell({"type": "talking", "on": False})

    def match(self, got: dict, found: list, sure: list | None, heard: dict, ears: dict) -> dict:
        """The proposal with what was measured in its place."""
        got = {k: v for k, v in got.items() if k not in ("original", "search", "undo", "recall", "transport", "idea")}
        got["parts"] = [x for x in got.get("parts") or () if isinstance(x, dict) and (x.get("slot") not in ("bass", "drums") or x.get("on"))]
        got["parts"] += [{"slot": x, "on": True} for x in ("bass", "drums") if x not in {p.get("slot") for p in got["parts"]}]      # he came for a band
        bpm = float(heard["bpm"])
        id_ = sure[0] if sure else got.get("song_id") if got.get("song_id") in {r[0] for r in found} else None
        got.pop("song_id", None)
        laid = lay(self.s.library.get(id_)["bars"], heard["bars"]) if id_ else None
        if laid and not sure and laid.alike < 0.5:       # another tune than somebody thought
            id_ = laid = None
        if laid:
            got["song_id"] = id_
            got["_shift"] = 0
            if laid.alike >= 0.45:                       # sure enough of where it is in the tune
                got["_shift"], bpm = laid.shift, bpm * laid.times
        else:
            got["_heard"] = {k: heard[k] for k in ("title", "composer", "bars", "marks", "key", "minor", "bpm", "meter", "bar_times", "source", "genre") if k in heard}
        got["tempo"], self.last_link = bpm, id_
        settings = got["settings"] = dict(got["settings"]) if isinstance(got.get("settings"), dict) else {}
        settings.pop("swing", None)
        if place := swing(heard, laid) if laid else heard.get("swing"):
            settings["swing"] = place
        return got

    async def _listen(self, url: str, named: asyncio.Future) -> dict:
        """The recording measured by a process of its own; the sound is deleted afterwards."""
        p = await asyncio.create_subprocess_exec(sys.executable, "-m", "backend.bandbox.listen", url, cwd=ROOT, limit=2**24,
                                                 stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            async for line in p.stdout:
                e = json.loads(line)
                if e.get("title") and not named.done():
                    named.set_result(str(e["title"]))
                if "problem" in e:
                    raise PermissionError(e["problem"])
                if "heard" in e:
                    return e["heard"]
            raise PermissionError("Listening stopped before it was finished.")
        finally:
            if p.returncode is None:
                p.terminate()                        # it clears its folder away unless it is stopped half-way
                await p.wait()

    def _find(self, text: str) -> list[list]:
        mine = [[m["id"], m["title"], m.get("composer", ""), m.get("key", ""), m.get("genre", ""), m.get("meter", 4), len(m["bars"])] for m in self.s.library.mine()]
        return find(mine + self.s.library.index(), text)

    def _known(self, id_: Any, found: list) -> bool:
        return bool(id_) and (id_ == self.s.song["id"] or any(r[0] == id_ for r in found))

    async def _model(self, job: dict, wait: float = WAIT_S) -> dict:
        lead = self.s.leader
        if lead.info()["usd"] >= lead.cap:
            raise PermissionError(f"Today's ${lead.cap:.2f} for the AI is spent. The buttons still do everything.")
        p = await asyncio.create_subprocess_exec(sys.executable, "-m", "backend.director.talk", cwd=ROOT, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        try:
            out, _ = await asyncio.wait_for(p.communicate(json.dumps(job).encode()), wait)
        finally:
            if p.returncode is None:
                p.kill()
                await p.wait()
        got = json.loads(out)
        if got.get("cost"):
            lead.spend(float(got["cost"]))
            self.s.tell({"type": "leader", **lead.info()})
        if "problem" in got:
            raise PermissionError(got["problem"])
        return got["reply"]

    def context(self, text: str, found: list) -> dict:
        s = self.s
        return {"he_says": text, "conversation": [{m["who"]: m["text"]} for m in list(self.said)[-9:-1]],
                "now": {"song_id": s.song["id"], "tune": s.song["title"], "key": s.song["key"], "transposed_by": s.shift, "meter": s.plans[s.revision]["meter"], "style": s.genre,
                        "tempo": s.bpm, "mode": s.mode, "playing": s.playing != "stopped", "players": s.players, "ai": s.ai, "director": s.leader.director,
                        "settings": {k: v for k, v in s.tweaks.items() if k not in ("idea", "follow_chords", "free", "motifs")},
                        "parts": [{"slot": x.slot, "name": x.name, "on": x.on, "volume": x.volume} for x in s.strips]},
                "songs_found": [{"id": r[0], "title": r[1], "by": r[2], "key": r[3], "style": r[4], "meter": r[5], "bars": r[6]} for r in found],
                "styles": {g.id: [g.name, g.bpm] for g in GENRES.values()},
                "trios": {k: t.name for k, t in TRIOS.items()}, "bass_players": list(PERSONALITIES["bass"]), "drum_players": list(PERSONALITIES["drums"]),
                "setups": self._setups(), "today": time.strftime("%A %d %B %H:%M"), "tastes": self.kept["tastes"],
                "lately": [f"{round((time.time() - t) / 60, 1)} min ago: {w}" for t, w in list(self.lately)[-24:]],
                "music": s.leader.hearing.read(24, s.leader.lead), "his_phrases": s.leader.phrases.told(s.leader.now, 8),
                "decisions": [f"{round((time.time() - d['at']) / 60, 1)} min ago: {d['what']} ({d['why']}), {d['did']}. Heard: {d.get('heard', '')}" for d in list(s.leader.log)[-8:]]}

    # ----- what it proposed, checked ------------------------------------------------------------------

    def take(self, got: dict, found: list) -> None:
        s, say = self.s, " ".join(str(got.get("say") or "").split())[:1200]
        do, wrong = self.check(got, found)
        if got.get("remember"):
            taste = " ".join(str(got["remember"]).split())[:120]
            self.kept["tastes"] = [*[t for t in self.kept["tastes"] if t != taste], taste][-20:]
        if got.get("save_as"):
            self.kept["saved"][str(got["save_as"]).strip()[:40]] = self.setup()
        if got.get("remember") or got.get("save_as"):
            self._write()
        if got.get("undo"):
            self.line("band", say or "Back to how it was.")
            self.take_back(quiet=True)
            return
        if got.get("transport") == "stop":
            self.line("band", say)
            s.do_stop({})
            return
        words = self.words(do)
        live = s.playing in ("playing", "counting") and bool(do)
        self.line("band", say + (" " + " ".join(wrong) if wrong else ""), did=words, soon=live)
        if live:
            self.waiting.append((do, words))
        elif do:
            self.apply(do)

    def check(self, got: dict, found: list) -> tuple[dict, list[str]]:
        """Only what Band Box has, inside its limits; and what had to be left out, in words."""
        do: dict[str, Any] = {}
        wrong: list[str] = []
        part = lambda k: got[k] if isinstance(got.get(k), dict) else {}

        def number(x: Any, low: float, high: float) -> float | None:
            try:
                x = float(x)
            except (TypeError, ValueError):
                return None
            return max(low, min(high, x)) if math.isfinite(x) else None

        if got.get("recall"):
            kind, _, name = str(got["recall"]).partition(":")
            x = self.kept["saved"].get(name) if kind == "saved" else next((p["setup"] for p in self.kept["played"] if str(round(p["at"])) == name), None)
            if x:
                do["back"] = x
            else:
                wrong.append("I could not find that setup.")
        if got.get("song_id"):
            if self._known(got["song_id"], found):
                if got["song_id"] != self.s.song["id"]:
                    do["song"] = str(got["song_id"])
            else:
                wrong.append("That tune is not in the songbook.")
        if got.get("_heard"):                        # not in the songbook: the changes as they were heard
            do["original"] = {**got["_heard"], "id": ""}
        new = part("original")
        if new.get("bars") and "song" not in do:
            titles = {" ".join(_words(r[1])) for r in self.s.library.index()}
            title = str(new.get("title") or "New vamp")[:60]
            if " ".join(_words(title)) in titles:
                title += " (a new one)"
            do["original"] = {"title": title, "key": self._key(new.get("key")), "meter": int(number(new.get("meter"), 2, 7) or 4),
                              "bars": [str(b)[:60] for b in new["bars"][:32]], "composer": "Band Box", "style": "New", "source": {"kind": "band"}}
        if got.get("style") in GENRES:
            do["style"] = got["style"]
        if (x := number(got.get("tempo"), 40, 320)) is not None:
            do["tempo"] = round(x)
        if got.get("key") and "original" not in do and (k := self._key(str(got["key"]).rstrip("m"))):
            do["key"] = k
        if "_shift" in got:
            do["shift"] = got["_shift"]
        if got.get("mode") in ("chart", "jam", "free"):
            do["mode"] = got["mode"]
        if got.get("trio") in TRIOS:
            do["trio"] = got["trio"]
        for slot, k in (("bass", "bass_player"), ("drums", "drum_player")):
            if got.get(k) in PERSONALITIES[slot]:
                do.setdefault("players", {})[slot] = got[k]
        from .studio import clean_tweaks
        tweaks = {}
        for k, v in part("settings").items():
            try:
                tweaks |= {a: b for a, b in clean_tweaks({k: v}).items() if a not in ("follow_chords", "free", "motifs") and b == b}
            except (TypeError, ValueError):
                continue
        if tweaks:
            do["settings"] = tweaks
        do["parts"] = [{"slot": str(x["slot"]), "set": {k: bool(x[k]) if k == "on" else number(x[k], 0, 127) or 0 for k in ("on", "volume") if x.get(k) is not None}}
                       for x in got.get("parts") or () if isinstance(x, dict) and x.get("slot")]
        dials = {k: v for k in DIALS if (v := number(part("director").get(k), 0, 100)) is not None}
        if dials:
            do["director"] = dials
        if isinstance(got.get("ai"), bool) and got["ai"] != self.s.ai:
            do["ai"] = got["ai"]
        b = part("build")
        if (m := number(b.get("minutes"), 0.25, 20)) and (x := number(b.get("energy"), -0.4, 0.4)):
            do["build"] = (m, x)
        idea = clean_idea({**part("idea"), "phrase": ""})
        if idea and not (idea["kind"] in WITH_FIGURE and len(idea["figure"]) < 2):
            do["idea"] = idea
        if "idea" in do:                             # the drums' solos would be in its way
            do.get("settings", {}).pop("trade", None)
        he = next((m["text"].lower() for m in reversed(self.said) if m["who"] == "you"), "")
        if "key" in do and not re.search(r"\b(key|transpose|(in|to) [a-g]([b#♭♯]|\b| ?flat| ?sharp))", he):
            do.pop("key")                            # nobody asked for another key
        if "original" in do and "style" not in do:
            do.update({"style": g.id for g in GENRES.values() if g.id.replace("-", " ") in he or g.id.split("-")[0] in he and g.id in ("bossa", "samba", "funk", "ballad", "jazz-waltz")})
            if "style" in do and "tempo" not in do:
                do["tempo"] = min(320, GENRES[do["style"]].bpm * (2 if "/8" in he else 1))
        if got.get("transport") == "start" and re.search(r"\b(play|start|go|jam|begin|hit it|count)\b", he) or re.match(r"(ok(ay)? |now |please )*(play|start|hit it)\b", he) and not got.get("search"):
            do["start"] = True
        if "trio" in do and "style" not in do:       # these are jazz trios, whatever the tune was
            tune = self.s.library.get(do["song"])["genre"] if "song" in do else self.s.genre
            if "original" not in do and tune in GENRES and GENRES[tune].family != "Jazz":
                do["style"] = "even-eighths"
                do.setdefault("tempo", int(self.s.library.get(do["song"])["bpm"]) if "song" in do else self.s.bpm)
        return {k: v for k, v in do.items() if v not in ([], {}, None)}, wrong

    @staticmethod
    def _key(k: Any) -> str | None:
        k = str(k or "").strip().replace("♭", "b").replace("♯", "#")
        k = k[:1].upper() + k[1:2] if k[1:2] in ("b", "#") else k[:1].upper()
        k = SAME.get(k, k)
        return k if k in NOTES else None

    def words(self, do: dict) -> str:
        """What is going to change, for the page: the settings, not what the model says about them."""
        s, out = self.s, []
        if "back" in do:
            out.append(f"back to {do['back']['title']}")
        if "song" in do:
            out.append(s.library.get(do["song"])["title"])
        if "original" in do:
            out.append(f"new: {do['original']['title']} ({' | '.join(do['original']['bars'][:8])})")
        if "style" in do:
            out.append(GENRES[do["style"]].name)
        if "tempo" in do:
            out.append(f"tempo {do['tempo']}")
        if "key" in do:
            out.append(f"in {do['key']}")
        if do.get("shift"):
            out.append(f"in {NOTES[(NOTES.index(self._key(s.library.get(do['song'])['key'] if 'song' in do else s.song['key'])) + do['shift']) % 12]}, as recorded")
        if "mode" in do:
            out.append({"chart": "play the chart", "jam": "jam on the tune", "free": "free jam"}[do["mode"]])
        if "trio" in do:
            out.append(TRIOS[do["trio"]].name)
        out += [f"{slot}: {PERSONALITIES[slot][who].name}" for slot, who in do.get("players", {}).items()]
        out += [f"{k.replace('_', ' ')} {'on' if v is True else 'off' if v is False else v}" for k, v in do.get("settings", {}).items() if v != s.tweaks.get(k)]
        out += [f"{x['slot']} {'on' if x['set']['on'] else 'out'}" if "on" in x["set"] else f"{x['slot']} level {round(x['set']['volume'])}" for x in do.get("parts", []) if x["set"]]
        out += [f"{k} {round(v)}" for k, v in do.get("director", {}).items()]
        if "ai" in do:
            out.append(f"AI bandleader {'on' if do['ai'] else 'off'}")
        if "build" in do:
            out.append(f"{'build' if do['build'][1] > 0 else 'come down'} over {do['build'][0]:g} min")
        if "idea" in do:
            out.append(do["idea"]["kind"].replace("_", " "))
        return ", ".join(out)

    def apply(self, do: dict) -> None:
        s = self.s
        self.undo = [*self.undo, self.setup()][-20:]
        was_playing = s.playing != "stopped"

        def each(what: Any, c: dict) -> None:
            try:
                what(c)
            except Exception as exc:  # noqa: BLE001 - one thing that cannot be done must not cost the others
                self.line("band", f"One part of that did not work: {exc}", trouble=True)

        if "back" in do:
            each(self.back, do["back"])
        if "original" in do:
            def write(c: dict) -> None:
                song = s.library.save({**c, "genre": do.get("style", s.genre), "bpm": do.get("tempo")})
                s.tell({"type": "mine", "songs": s.library.mine()})
                s.do_load({"id": song["id"]})
            each(write, do["original"])
        if "song" in do:
            each(s.do_load, {"id": do["song"]})
        if "style" in do and do["style"] != s.genre:
            each(s.do_genre, {"id": do["style"], "tempo": "tempo" not in do})
        if "tempo" in do:
            each(s.do_tempo, {"bpm": do["tempo"]})
        if "key" in do:
            each(s.do_shift, {"by": NOTES.index(do["key"]) - NOTES.index(self._key(s.song["key"]) or "C")})
        if "shift" in do:
            each(s.do_shift, {"by": do["shift"]})
        if "mode" in do:
            each(s.do_mode, {"to": do["mode"]})
        if "trio" in do:
            each(s.do_trio, {"id": do["trio"]})
        for slot, who in do.get("players", {}).items():
            each(s.do_player, {"slot": slot, "who": who})
        if "settings" in do:
            each(s.do_tweak, {"set": do["settings"]})
        for x in do.get("parts", []):
            each(s.do_strip, x)
        if "director" in do:
            each(s.do_director, {"set": do["director"]})
        if "ai" in do:
            each(s.do_ai, {"on": do["ai"]})
        if "build" in do:
            self._build = (time.monotonic(), do["build"][0] * 60, do["build"][1])
        if do.get("start") and s.playing == "stopped" and not was_playing:
            each(s.do_play, {})
        if "idea" in do:
            if s.playing == "playing" and s.leader.now >= 0:
                n = s.leader.now - s.leader.lead + 1
                s.leader.begin(do["idea"], n)
                s._send_tweaks()
            else:
                self.line("band", "The band has to be playing for that one.")

    def take_back(self, quiet: bool = False) -> None:
        self.waiting.clear()
        self._build, self.lift = None, 0.0
        if not self.undo:
            self.line("band", "There is nothing to take back.")
            return
        self.back(self.undo.pop())
        if not quiet:
            self.line("band", "Back to how it was.")

    # ----- while the band plays ---------------------------------------------------------------------

    def plan(self, e: dict) -> None:
        if e["bar"] % 4 == 0:
            him = "you rested" if e.get("touch") is None else f"you {'hard' if (e.get('energy') or 0) > .25 else 'soft' if (e.get('energy') or 0) < -.25 else 'as usual'}, {e['density']:.0f} attacks a bar"
            self.lately.append((time.time(), f"{self.s.song['title']} at {self.s.bpm}: energy {e['heat']:.1f}, bass {e['bass']}, drums {e['drums']}"
                                + (f", {e['idea']}" if e.get("idea") else "") + (", drum solo" if e.get("solo") else "") + f"; {him}"))

    def bar(self, n: int) -> None:
        """A bar begins. What he asked for comes in with the next four."""
        if n % 4 == 3 and self.waiting:
            todo, self.waiting = self.waiting, []
            for do, _ in todo:
                self.apply(do)
        if self._build and n % 2 == 1:
            began, long, to = self._build
            part = min(1.0, (time.monotonic() - began) / long)
            self.lift = to * part
            if part == 1:                            # stays there until the tune is over
                self._build = None
            self.s._send_tweaks()

    def stopped(self) -> None:
        self._build, self.lift = None, 0.0
        todo, self.waiting = self.waiting, []
        for do, _ in todo:
            self.apply(do)

    async def close(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)


__all__ = ["Talk", "find"]
