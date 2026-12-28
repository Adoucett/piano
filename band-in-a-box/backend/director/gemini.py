"""A language model as the trio's musical conscience: every eight bars it reads a short
report of the playing, with every note he played, and says where the next eight could go.

It runs as a process of its own, one report a line in and one answer a line out, so
nothing that plays ever waits for the network. It is told everything he plays
(his wish, 28 December 2026) as notes, not as audio. The key is in the Mac's Keychain:

    security add-generic-password -U -s bandbox-gemini -a bandbox -w
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any

from ..engine.ideas import CHANGES, KINDS, WITH_FIGURE

MODEL = "gemini-3.5-flash-lite"
PRICE = (0.30e-6, 2.50e-6)       # dollars a token, in and out (ai.google.dev, 28 December 2026)
URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
WAIT_S = 6.0                     # later than this it is about music that is over

BRIEF = """You are the bass player and the drummer of a jazz trio, thinking as one between phrases. \
The pianist leads and improvises. Every eight bars you get a report with every note he played and decide how to play the next eight.
Play like people with taste: tell a story over several choruses, leave space, let tension build and then release it. \
Do not simply copy how loud or busy he is: sometimes lay under him, sometimes push. If he is building, help him arrive. \
If he rests, say something, then get out of the way. Staying as you are is often right; change one or two things, not everything. \
Trade fours rarely, and only when he leaves room. Do not repeat what you said before.
"music" has it bar by bar. "he" is the piano, each note as "beat name touch length": beat from 0, touch 1 to 127, length in beats; then his pedal and what your bass and chords played under him. \
READ IT like a great musician listening hard: his melody, left hand and voicings, substitutions and outside notes against the chords, motifs and how he develops them, rhythm and where he sits on the beat, touch, register, where he breathes, where he is heading. \
Put the most telling thing in "heard": one concrete observation with bar numbers and note names, only what is really in the notes, at most 25 words. Then let it decide what you do.
Think of the whole performance as one story: "chapter" says where you are in it, and "story" in the report is what has happened so far. \
Build, contrast, arrive once or twice, come back to something from earlier, and notice when it wants to end.
You may also START something yourselves with "idea", from the first bar of the next phrase. If "may_start_an_idea" is true it is time to: choose the one that suits what he just played, \
a subtle one (pedal, bass_out, drums_out) if he is in full flow, a riff or vamp on his own phrase if he is making motifs, a break before a peak. Otherwise "none". \
riff: bass, drums and chords play a short figure together, then leave him the same space to answer, and again. vamp: the figure goes round while he plays over it. \
break: one hit, then silence, and he is alone for "bars" (1 or 2): the best way into a solo chorus or a new peak. drums_out, bass_out: that one stops (2 to 4 bars). \
pedal: the bass stays on one note. bass_solo: the bass takes the figure and develops it, usually when he rests.
riff, vamp and bass_solo need a figure. Best is to use something HE played: put its id from "his_phrases" in "phrase" and say in "change" how it comes back \
(as_is, stretch, squeeze, fragment, upside_down, higher). Then leave "figure" empty. Or write your own in "figure": 3 to 7 notes, beat counted from 0 in halves, \
within one or two bars, step in half steps above the chord's root (-5 to 12). Make it a hook: mostly off the beat, leaps and repeated notes, a rest in it; never plain quarter notes up the scale. Like 0.5:0 1.5:0 2:3 3.5:-2, or 0:7 1.5:5 2.5:0 4.5:3 5.5:0. It is fitted to the chords for you.
"how_he_took_it" says what he did with your last ideas. Taken up: develop it further. Ignored: leave it alone and try something else later.
"director" is how he wants you to be, 0 to 100: initiative, risk (harmony and rhythm), memory (bringing back his ideas), space (staying out of his way).
"band_check" is criticism of your own playing: fix what it says.
"why" is the musical reason, at most fifteen plain words.
All numbers are changes from the band's normal playing: energy and busy 0 is normal; chords, fills and answers 1 is normal. \
bass and drums "auto" lets the player choose bar by bar; name a feel only when you mean it.
"say" is what you would mutter to each other: at most ten plain words, about the music."""


def _number(low: float, high: float) -> dict:
    return {"type": "number", "minimum": low, "maximum": high}


LIMITS = {"energy": (-0.3, 0.3), "busy": (-0.35, 0.35), "chords": (0.3, 1.5), "fills": (0.0, 2.0), "answers": (0.0, 2.0)}
FEELS = {"bass": ("auto", "two", "broken", "walk", "pedal"), "drums": ("auto", "brushes", "ride", "hats")}
CHAPTERS = ("opening", "exploring", "building", "peak", "release", "closing")
IDEA = {"idea": {"type": "string", "enum": ["none", *KINDS]}, "bars": {"type": "integer", "enum": [1, 2, 4, 8]}, "phrase": {"type": "string"},
        "change": {"type": "string", "enum": list(CHANGES)},
        "figure": {"type": "array", "maxItems": 8, "items": {"type": "object", "properties": {"beat": {"type": "number"}, "step": {"type": "integer"}}, "required": ["beat", "step"]}}}
SCHEMA = {"type": "object",
          "properties": {"heard": {"type": "string"}, "say": {"type": "string"}, **{k: _number(*v) for k, v in LIMITS.items()},
                         **{k: {"type": "string", "enum": list(v)} for k, v in FEELS.items()}, "trade": {"type": "integer", "enum": [0, 4]},
                         "chapter": {"type": "string", "enum": ["opening", "exploring", "building", "peak", "release", "closing"]}, **IDEA, "why": {"type": "string"}},
          "required": ["heard", "say", *LIMITS, *FEELS, "trade", "chapter", "idea", "bars", "phrase", "change", "figure", "why"]}


def clean_idea(got: dict) -> dict | None:
    """What it wants to start, or None when there is nothing in it that can be played."""
    kind = got.get("idea")
    if kind not in KINDS:
        return None
    figure = []
    for n in got.get("figure") or ():
        try:
            figure.append([float(n["beat"]), int(n["step"])])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    figure = [n for n in figure if 0 <= n[0] < 14]
    phrase = str(got.get("phrase") or "")[:8]
    if kind in WITH_FIGURE and len(figure) < 2 and not phrase:
        return None
    bars = got.get("bars") if got.get("bars") in (1, 2, 4, 8) else 4
    return {"kind": kind, "bars": min(bars, 2) if kind == "break" else min(bars, 4) if kind in ("drums_out", "bass_out") else max(4, bars),
            "phrase": phrase, "change": got["change"] if got.get("change") in CHANGES else "as_is", "figure": figure[:8]}


def clean(got: Any) -> dict:
    """Whatever came back, inside the limits. Raises ValueError if it is no answer at all."""
    if not isinstance(got, dict):
        raise ValueError("not an answer")
    out: dict[str, Any] = {"say": " ".join(str(got.get("say", "")).split())[:120]}
    for k, (low, high) in LIMITS.items():
        x = float(got.get(k, 0.0 if low < 0 else 1.0))
        if x != x:
            raise ValueError("not a number")
        out[k] = round(max(low, min(high, x)), 3)
    for k, names in FEELS.items():
        out[k] = got[k] if got.get(k) in names else "auto"
    out["trade"] = 4 if got.get("trade") == 4 else 0
    out["chapter"] = got["chapter"] if got.get("chapter") in CHAPTERS else ""
    out["why"] = " ".join(str(got.get("why") or "").split())[:160]
    out["heard"] = " ".join(str(got.get("heard") or "").split())[:240]
    out["idea"] = clean_idea(got)
    return out


def key() -> str:
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"]
    try:
        return subprocess.run(["/usr/bin/security", "find-generic-password", "-s", "bandbox-gemini", "-w"],
                              capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def read(reply: dict, check: Any = clean) -> tuple[dict, float]:
    """(the direction, what it cost in dollars) from the service's reply."""
    use = reply.get("usage") or {}
    cost = use.get("total_input_tokens", 0) * PRICE[0] + (use.get("total_output_tokens", 0) + (use.get("total_thought_tokens") or 0)) * PRICE[1]
    text = "".join(c.get("text", "") for s in reply.get("steps") or () if s.get("type") == "model_output" for c in s.get("content") or ())
    return check(json.loads(text)), cost


def ask(report: Any, secret: str, brief: str = BRIEF, schema: dict = SCHEMA, check: Any = clean, most: int = 600, wait: float = WAIT_S) -> tuple[dict, float]:
    if schema is SCHEMA:                         # when it is time for an idea, "none" is no answer; when it is not, it is the only one
        kinds = list(KINDS) if report.get("may_start_an_idea") else ["none"]
        schema = {**SCHEMA, "properties": {**SCHEMA["properties"], "idea": {"type": "string", "enum": kinds}}}
    body = {"model": MODEL, "system_instruction": brief, "input": report if isinstance(report, list) else json.dumps(report), "store": False,
            "generation_config": {"thinking_level": "minimal", "max_output_tokens": most},
            "response_format": {"type": "text", "mime_type": "application/json", "schema": schema}}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json", "x-goog-api-key": secret})
    with urllib.request.urlopen(req, timeout=wait) as r:
        return read(json.load(r), check)


def trouble(exc: Exception) -> str:
    """What went wrong, for him to read."""
    if isinstance(exc, urllib.error.HTTPError):
        return {400: "Gemini did not accept the request.", 401: "Gemini did not accept the key.", 403: "Gemini did not accept the key.",
                429: "Gemini says the quota is used up for now."}.get(exc.code, f"Gemini answered {exc.code}.")
    return str(exc) if isinstance(exc, PermissionError) else f"No answer from Gemini ({type(exc).__name__})."


def main() -> None:
    os.nice(10)
    secret = key()
    for line in sys.stdin:
        began, out = time.monotonic(), {}
        try:
            job = json.loads(line)
            out["id"] = job["id"]
            if not secret:
                raise PermissionError("There is no Gemini key in the Keychain.")
            out["direction"], out["cost"] = ask(job["report"], secret)
        except Exception as exc:  # noqa: BLE001 - only advice; say so and wait for the next report
            out["problem"] = trouble(exc)
        out["took"] = round(time.monotonic() - began, 2)
        print(json.dumps(out), flush=True)


if __name__ == "__main__":
    main()


__all__ = ["BRIEF", "IDEA", "MODEL", "ask", "clean", "clean_idea", "key", "read", "trouble"]
