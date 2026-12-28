"""The AI bandleader's place in Band Box: what it is told, when its advice counts, and
what it may cost. Off until he switches it on.

It turns the same knobs he has, on top of where he left them, for the next phrase only.
It cannot touch the notes, the tune, the key, the tempo, the mixer or Logic. A late,
broken or missing answer changes nothing.
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from collections import deque
from datetime import date
from pathlib import Path
from typing import Any, Callable

from .hearing import Hearing, name
from ..engine.ideas import WITH_FIGURE, swung, told_again, tidy

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
PHRASE = 8                       # bars between two opinions
ASK_AT = 4                       # ... asked for at this bar of the phrase, so slow answers still make it
LEAST_S = 13                     # seconds between two questions: at fast tempos every other phrase
KEEP = 12                        # bars an opinion holds when no other comes
CAP = 0.50                       # dollars a day, unless settings.json says otherwise ("ai_cap")

# What he can ask it to be, 0 to 100 each.
DIALS = ("initiative", "risk", "memory", "space")
DIRECTORS = {"sideman": ("The Sideman", (10, 25, 50, 85)), "conversationalist": ("The Conversationalist", (55, 45, 85, 65)),
             "producer": ("The Producer", (40, 35, 60, 60)), "explorer": ("The Explorer", (60, 90, 55, 50)),
             "minimalist": ("The Minimalist", (25, 40, 60, 100)), "instigator": ("The Instigator", (95, 75, 60, 30))}
NORMAL = dict(zip(DIALS, (35, 55, 75, 70)))


def clean_director(given: Any) -> dict:
    out = dict(NORMAL)
    for k in DIALS:
        try:
            out[k] = max(0, min(100, int(given[k])))
        except (KeyError, TypeError, ValueError, OverflowError):
            pass
    return out


class Phrases:
    """His phrases, to be brought back later."""

    def __init__(self) -> None:
        self.all: deque[dict] = deque(maxlen=24)
        self._n = 0

    def hear(self, bar: int, said: list, meter: int) -> None:
        if len(said) < 3:
            return
        last = self.all[-1] if self.all else None
        if last and [n[1] for n in last["said"][:3]] == [n[1] for n in said[:3]] and bar - last["bar"] <= 4:
            last["said"] = said                  # the same one, grown longer
            return
        self._n += 1
        self.all.append({"id": f"p{self._n}", "bar": bar, "said": said, "meter": meter})

    @staticmethod
    def _rhythm(p: dict) -> frozenset:
        first = p["said"][0][0]
        return frozenset(q - first for q, _ in p["said"][:8])

    def told(self, bar: int, most: int = 6) -> list[dict]:
        alike = lambda p: sum(len(self._rhythm(p) & self._rhythm(o)) >= 0.75 * len(self._rhythm(p) | self._rhythm(o)) for o in self.all)
        times = {p["id"]: alike(p) for p in self.all}
        pick = list(self.all)[-most + 2:] + sorted(self.all, key=lambda p: -times[p["id"]])[:2]
        out = []
        for p in sorted({p["id"]: p for p in pick}.values(), key=lambda p: p["bar"]):
            beats, keys = [n[0] for n in p["said"]], [n[1] for n in p["said"]]
            top = keys.index(max(keys))
            shape = "arch" if 0 < top < len(keys) - 1 and keys[top] - max(keys[0], keys[-1]) >= 3 else \
                "rising" if keys[-1] - keys[0] > 2 else "falling" if keys[0] - keys[-1] > 2 else "level"
            out.append({"id": p["id"], "bars_ago": max(0, bar - p["bar"]), "notes": len(keys), "beats_long": round(beats[-1] - beats[0], 1),
                        "off_the_beat": round(sum(b % 1 != 0 for b in beats) / len(beats), 1), "shape": shape, "melody": " ".join(f"{q:g}:{name(k)}" for q, k in p["said"]), "times_heard": times[p["id"]]})
        return out

    def get(self, id_: str) -> dict | None:
        return next((p for p in self.all if p["id"] == id_), None)


class Leader:
    def __init__(self, home: Path, tell: Callable[[dict], None], changed: Callable[[], None], cap: float = CAP) -> None:
        self.file, self.tell, self.changed, self.cap = home / "ai.json", tell, changed, cap
        self.on = False
        self.director = dict(NORMAL)
        self.phrases, self.hearing = Phrases(), Hearing()
        self.idea: tuple = ()                    # what the band has been told to start, in the band's own bars
        self.ideas: deque[dict] = deque(maxlen=5)        # and how he took the last ones
        self.log: deque[dict] = deque(maxlen=60)         # every decision, for the page
        self.story: list[str] = []
        self.lead, self.meter, self.now = 0, 4, -1       # bars of introduction, beats in a bar, the bar now sounding
        self._last_idea = -99
        self._told, self._fast = -1, False
        self.groove = False                      # the style has a bass and drum pattern of its own
        self.advice: dict | None = None          # what counts now
        self.said: deque[str] = deque(maxlen=4)
        self._next: tuple[int, dict] | None = None       # (first bar it is for, advice)
        self._bars: dict[int, dict] = {}
        self._until = 0
        self._asked: tuple[int, int] | None = None       # (id, the bar it is for)
        self._id = 0
        self._sleep_until = 0.0
        self._process: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task | None = None
        try:
            got = json.loads(self.file.read_text())
            self.spent = {"day": str(got["day"]), "usd": float(got["usd"]), "calls": int(got["calls"])}
        except (OSError, ValueError, KeyError, TypeError):
            self.spent = {"day": "", "usd": 0.0, "calls": 0}

    def info(self) -> dict:
        today = self.spent if self.spent["day"] == str(date.today()) else {"usd": 0.0, "calls": 0}
        return {"on": self.on, "usd": round(today["usd"], 4), "calls": today["calls"], "cap": self.cap, "say": (self.advice or {}).get("say", ""), "director": self.director}

    # ----- on and off -------------------------------------------------------------------

    def start(self) -> None:
        if not self.on:
            self.on = True
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self.on = False
        self.forget()
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def forget(self) -> None:
        """The music stopped or another tune is up."""
        had, self.advice, self._next, self._asked = self.advice or self.idea, None, None, None
        self.idea, self.now, self._last_idea, self._told = (), -1, -99, -1
        self.phrases = Phrases()
        self.ideas.clear()
        self.story.clear()
        self._bars.clear()
        self.said.clear()
        if had:
            self.changed()

    # ----- what it hears ------------------------------------------------------------------

    def plan(self, e: dict) -> None:
        """The band's plan for a bar, as it goes to the page."""
        self._bars[e["bar"]] = e
        self.phrases.hear(e["bar"], e.get("said") or [], self.meter)
        if self.idea and e["bar"] == self.idea[1] and self.ideas:
            if e.get("idea") in (self.idea[0], "answer"):
                self._note(self.ideas[-1]["log"], "playing")
            else:
                self.ideas[-1]["took"] = "never played"
                self._note(self.ideas[-1]["log"], "left out: the tune was ending or there was a solo")
        for k in [k for k in self._bars if k < e["bar"] - 2 * PHRASE]:
            del self._bars[k]

    def bar(self, n: int, about: dict) -> None:
        """A bar begins. ``n`` counts from the top of the tune, without an introduction."""
        self.lead, self.now, self.meter = about.get("lead_in", 0), n + about.get("lead_in", 0), about.get("beats_in_a_bar", 4)
        self.groove = bool(about.get("own_groove"))
        self._fast = 60 / max(40, about.get("tempo", 120)) * self.meter * PHRASE < LEAST_S
        self._judge()
        if not self.on or n < 0:
            return
        if self._next and n >= self._next[0] - 1:        # the bar ahead is about to be written
            (first, advice), self._next = self._next, None
            if n <= first + 3:
                self.advice, self._until = advice, first + KEEP + (PHRASE if self._fast else 0)
                line = self._write("; ".join(filter(None, [self._words(advice, self.groove), advice.get("chapter")])), advice.get("why", ""), did=f"from bar {max(first, n + 1) + 1}", heard=advice.get("heard", ""))
                if advice.get("idea") and self._may(n + 1):
                    late = n >= first
                    self.begin(advice["idea"], first + 4 if late else first, 4 if late else 8, line)
                self.said.append(advice["say"])
                self.changed()
                self.tell({"type": "leader", **self.info()})
            else:
                self._write("an answer that came too late", "", "dropped")
        elif self.advice and n >= self._until:
            self.advice = None
            self.changed()
            self.tell({"type": "leader", **self.info()})
        if n % PHRASE == ASK_AT and n >= ASK_AT:
            self._ask(n - n % PHRASE + PHRASE, about)

    # ----- starting something ----------------------------------------------------------------

    def _may(self, n: int) -> bool:
        """How often it may start something is his to say."""
        go = self.director["initiative"]
        return go > 0 and n - self._last_idea >= PHRASE * max(1, round(5 - 4 * go / 100)) - 1

    def begin(self, idea: dict, n: int, most: int = 8, line: dict | None = None) -> bool:
        """Have the band start this at bar ``n`` of the tune."""
        figure = tuple((q, p) for q, p in idea["figure"])
        his = self.phrases.get(idea["phrase"]) if idea["phrase"] else None
        if not his and line and idea["kind"] in WITH_FIGURE and self.director["memory"] >= 40 and not any(q % 1 for q, _ in figure):
            his = next((p for p in reversed(self.phrases.all) if self.now - p["bar"] <= 16), None)      # a dull one: his own is better
        if his:
            figure = told_again(his["said"], idea["change"], self.meter)
        else:
            figure = swung(tidy(figure, self.meter))
        if idea["kind"] in WITH_FIGURE and len(figure) < 2:
            if line:
                self._note(line, "no idea: there was nothing in it to play")
            return False
        self.idea = (idea["kind"], n + self.lead, min(idea["bars"], most), figure)
        self._last_idea = n
        words = idea["kind"].replace("_", " ") + (f" on his phrase from bar {his['bar'] - self.lead + 1} ({idea['change'].replace('_', ' ')})" if his else "")
        line = line or self._write("", "he asked for it")
        line["what"] = "; ".join(filter(None, [words, line["what"]]))
        self._note(line, "coming up")
        self.ideas.append({"idea": words, "at": self.idea[1], "bars": self.idea[2], "his": bool(his), "took": "", "log": line,
                           "spots": sorted({q for q, _ in figure}), "before": self._activity(self.now - 3, self.now)})
        return True

    def _activity(self, a: int, z: int) -> float | None:
        got = [b["density"] if b.get("touch") is not None else 0.0 for k, b in self._bars.items() if a <= k <= z]
        return sum(got) / len(got) if got else None

    def _judge(self) -> None:
        """What did he do with it? Measured here, from when he played, not from what."""
        for i in self.ideas:
            end = i["at"] + i["bars"]
            if i["took"] or self.now < end + 1:
                continue
            during, before = self._activity(i["at"] + 1, end), i["before"] or 0.0
            spots = [{round(q * 2) / 2 for q in b.get("spots") or ()} for k, b in self._bars.items() if i["at"] < k <= end]
            match = max((len(s & set(i["spots"])) / len(i["spots"]) for s in spots if len(s) <= 2.2 * len(i["spots"])), default=0.0) if i["spots"] else 0.0
            i["took"] = "unclear" if during is None else "he took it up" if match >= 0.6 and not i["his"] else "he stopped playing" if during < 0.3 * before else \
                "he played more" if during > 1.3 * before + 0.5 else "he went on as before"
            self._note(i["log"], i["took"])

    @staticmethod
    def _words(a: dict, groove: bool = False) -> str:
        out = [f"{w} {'up' if a[k] > mid else 'down'}" for k, mid, w in (("energy", 0, "energy"), ("busy", 0, "notes"), ("chords", 1, "chords"), ("fills", 1, "fills"), ("answers", 1, "answers"))
               if abs(a[k] - mid) >= (0.08 if mid == 0 else 0.2)]
        return ", ".join(out + [f"{k} {a[k]}" for k in ("bass", "drums") if a[k] != "auto" and not groove] + (["trading fours"] if a["trade"] else [])) or "stay as we are"

    def _write(self, what: str, why: str, did: str = "", heard: str = "") -> dict:
        self._id_log = getattr(self, "_id_log", 0) + 1
        line = {"id": self._id_log, "at": round(time.time()), "bar": max(0, self.now - self.lead) + 1, "what": what, "why": why, "did": did, "heard": heard}
        self.log.append(line)
        self.tell({"type": "leader_log", "line": dict(line)})
        self._to_disk(line)
        return line

    def _note(self, line: dict, did: str) -> None:
        line["did"] = did
        self.tell({"type": "leader_log", "line": dict(line)})
        self._to_disk(line)

    def _to_disk(self, line: dict) -> None:
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            with self.file.with_name("ai-log.jsonl").open("a") as f:
                f.write(json.dumps(line) + "\n")
        except OSError:
            log.exception("the AI's log")

    def _check(self, bars: list[dict]) -> list[str]:
        """The band's own faults over the last bars."""
        out, busy = [], [b for b in bars if b["density"] > 5]
        if busy and sum(bool(b.get("fill")) for b in busy) > len(busy) / 3:
            out.append("drum fills while he was busy")
        if busy and sum(b["busy"] > 0.6 for b in busy) > len(busy) / 2:
            out.append("the band was busy while he was busy")
        if len(self.said) >= 3 and len(bars) == PHRASE and len({(b["bass"], b["drums"]) for b in bars}) == 1 and max(b["heat"] for b in bars) - min(b["heat"] for b in bars) < 0.06:
            out.append("the same feel and level for eight bars")
        return out

    def report(self, about: dict) -> dict:
        bars = [self._bars[k] for k in sorted(self._bars)][-PHRASE:]
        played = [b for b in bars if b.get("touch") is not None]
        half = len(bars) // 2
        mean = lambda xs: round(sum(xs) / len(xs), 2) if xs else 0.0
        first, second = mean([b["density"] for b in bars[:half]]), mean([b["density"] for b in bars[half:]])
        bar = bars[-1]["bar"] if bars else 0
        if bars:
            took = next((f", {i['idea']}: {i['took']}" for i in reversed(self.ideas) if i["took"] and i["at"] > bar - 2 * PHRASE), "")
            self.story.append(f"bar {bar - self.lead + 1}: he {'rested' if not played else 'played ' + ('hard' if mean([b['energy'] for b in played]) > 0.25 else 'softly' if mean([b['energy'] for b in played]) < -0.25 else 'as usual')}"
                              f", {mean([b['density'] for b in bars]):.0f} attacks a bar, band {mean([b['heat'] for b in bars]):.1f} {bars[-1]['bass']}/{bars[-1]['drums']}{took}")
        story = self.story[:-6][::max(1, len(self.story) // 12)] + self.story[-6:]      # the whole of it, the older the thinner
        return {**{k: v for k, v in about.items() if k != "lead_in"}, "director": self.director, "story": story,
                "music": self.hearing.read(min(32, max(12, bar - self._told + 4)), self.lead),              # every bar since the last report, and four before
                "may_start_an_idea": self._may(bar - self.lead + PHRASE // 2 + 1), "band_check": self._check(bars),
                "his_phrases": self.phrases.told(bar) if self.director["memory"] else [],
                "how_he_took_it": [{"idea": i["idea"], "he": i["took"] or "still playing it"} for i in self.ideas],
                "pianist": {"how_hard_against_his_usual": mean([b["energy"] for b in played]), "attacks_a_bar": [b["density"] for b in bars],
                            "trend": "building" if second > first + 1.5 else "thinning out" if second < first - 1.5 else "steady",
                            "bars_he_rested": len(bars) - len(played), "loudness": [b.get("touch") for b in bars]},
                "band": {"energy": [b["heat"] for b in bars], "busy": mean([b["busy"] for b in bars]), "bass": bars[-1]["bass"] if bars else "",
                         "drums": bars[-1]["drums"] if bars else "", "left_the_chart_with_him": sum(bool(b.get("away")) for b in bars)},
                "your_last_direction": {k: v for k, v in (self.advice or {}).items() if k not in ("say", "why", "idea", "heard")}, "you_said_before": list(self.said)}

    def _ask(self, first: int, about: dict) -> None:
        p, today = self._process, self.info()
        if self._fast and self._told >= 0 and self.now - self._told < 2 * PHRASE - 1:
            return
        late = [self._bars[k] for k in sorted(self._bars)]
        if self._told >= 0 and len(late) > PHRASE and all(b.get("touch") is None for b in late):
            return                               # nobody has played since the last time: nothing to talk about
        if p is None or p.returncode is not None or self._asked or len(self._bars) < 4 or time.monotonic() < self._sleep_until:
            return
        if today["usd"] >= self.cap:
            self._sleep_until = time.monotonic() + 600
            self.tell({"type": "problem", "text": f"The AI bandleader has spent today's ${self.cap:.2f}. The band plays on without it."})
            return
        self._id += 1
        self._asked = (self._id, first)
        report = self.report(about)
        self._told = self.now
        p.stdin.write((json.dumps({"id": self._id, "report": report}) + "\n").encode())

    # ----- what it says -----------------------------------------------------------------------

    def spend(self, usd: float) -> None:
        day = str(date.today())
        if self.spent["day"] != day:
            self.spent = {"day": day, "usd": 0.0, "calls": 0}
        self.spent["usd"] += usd
        self.spent["calls"] += 1
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps(self.spent))

    def heard(self, e: dict) -> None:
        if e.get("cost"):
            self.spend(float(e["cost"]))
        asked, self._asked = self._asked, None
        if asked is None or asked[0] != e.get("id"):     # about a tune that is over
            return
        if "direction" in e:
            self._next = (asked[1], e["direction"])
        elif "problem" in e:
            self._sleep_until = time.monotonic() + 60
            self.tell({"type": "problem", "text": e["problem"] + " The band plays on; the AI tries again in a minute."})

    def over(self, tweaks: dict) -> dict:
        """His knobs with the advice on top. What he set himself is never overruled."""
        a = self.advice
        if not a:
            return dict(tweaks)
        out = dict(tweaks)
        for k in ("energy", "busy"):
            out[k] = tweaks[k] + a[k]
        for k in ("chords", "fills", "answers"):
            out[k] = tweaks[k] * a[k]
        for k in ("bass", "drums"):
            if tweaks[k] == "auto" and not self.groove:      # a bossa keeps its own bass
                out[k] = a[k]
        if not tweaks["trade"]:
            out["trade"] = a["trade"]
        return out

    async def _run(self) -> None:
        p = None
        try:
            while self.on:
                p = self._process = await asyncio.create_subprocess_exec(
                    sys.executable, "-m", "backend.director.gemini", cwd=ROOT, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
                async for line in p.stdout:
                    try:
                        self.heard(json.loads(line))
                    except Exception:  # noqa: BLE001
                        log.exception("from the bandleader")
                await p.wait()
                self._asked = None
                await asyncio.sleep(10)
        finally:
            self._process = None
            if p is not None and p.returncode is None:
                p.kill()
                await p.wait()


__all__ = ["CAP", "DIALS", "DIRECTORS", "Leader", "Phrases", "clean_director"]
