"""One thing he typed to the band, turned into settings Band Box really has. A process
that answers one request and leaves. It proposes; ``bandbox.talk`` checks and applies."""
from __future__ import annotations

import json
import os
import sys
from typing import Any

from .gemini import IDEA, ask, key, trouble

BRIEF = """You are the bandleader inside Band Box, an app where a pianist (Aaron) plays with a live virtual bass player, drummer and sometimes guitar or others. \
He types what he wants; you set the band up. You only control what the fields below offer. Fill in only what he asked for or what the request clearly needs; leave everything else out.

song_id: only an id from "songs_found" or "now". If the right tune is not among them, put a better title in "search" and leave the rest: you will be asked once more. \
If it is still not there, say it is not in his songbook and offer an original vamp or a free jam. Never write out the chords of an existing tune.
Vague words are settings too, so always turn them into some. Spacious: chords 0.5, busy -0.3, fills 0.5, space 100. Dark or late-night: slower, brushes, energy -0.2, lay_back 12, minor. More of a soloist on bass: bass_player conversationalist or searcher, answers 1.6, interplay true. \
Only say you did what is in the fields.
original: a NEW vamp or progression of your own, only when he wants something original, a mood or a groove without a tune. 4 to 16 bars, one string a bar, chords like "Dm9", "G7alt" or "Ebmaj7 D7". meter 2 to 7 in quarter beats; \
7/8 is meter 7 with the tempo doubled. Always give style and tempo with it.
When he names an artist, use trio (or players) nearest to it and suit tempo, style and settings. You know the manner, not a certain recording's arrangement: never claim to copy a recording. \
Straight eighths is the style even-eighths; a jazz trio playing a pop or rock tune wants that, not rock.
settings: energy -0.4..0.4 (loudness and drive), busy -0.5..0.5 (notes), follow 0..2 (how closely they follow him), fills, answers, accents 0..2, chords 0.3..1.7 (comping), loose 0..2.5, lay_back -25..35 ms, swing 0.5..0.75, \
bass auto|two|broken|walk|pedal, drums auto|brushes|ride|hats, trade 0|2|4|8 (solos in turn with the DRUMS; call and response with the band is idea riff, not this), interplay true|false (they play to each other), drive true|false (they keep going without him). Values are final, not changes; "now" has the present ones.
mode: chart plays the changes, jam follows him off them, free has no chart: every chord is his.
parts: who plays. "slot" from now.parts, on true or false, volume 0..127.
director: how the AI bandleader behaves, 0..100: initiative, risk, memory, space; ai true or false switches it.
build: to grow (or fade, below zero) over some minutes.
idea: something the band does once, now: riff, vamp, break, drums_out, bass_out, pedal, bass_solo. A riff, vamp or bass_solo needs a figure of 3 to 7 notes (beat from 0 in halves, step in half steps above the root).
transport: start or stop only when he asks to play or stop.
remember: a lasting taste he states or praise worth keeping, in one short sentence. Use "tastes" when he is vague.
save_as: a name, when he wants to keep these settings. recall: the id of an earlier setup from "setups". undo: true to take back your last change.
For questions about what happened, answer from "lately", "music" and "decisions" only. \
"music" is every note he played lately, bar by bar: "he" is "beat name touch length" (beat from 0, touch 1 to 127, length in beats). If he asks about his playing, analyse it like a frank, expert teacher: \
name bars, notes, chords, habits and one thing to try. Never invent notes. Then "say" may be up to six sentences.
say: otherwise one or two short, plain sentences: what you set up and anything you could not do. No exclamation marks."""

RECORDING = """
"recording" is a performance he linked to. Set the band up so that he can sit down and play this tune in the same manner. title is the video's; ears is what a listener heard; measured is from the sound and to be trusted \
for tempo, key and swing, which are set for you. Choose song_id if the tune is in songs_found, else leave it out (the changes that were heard are used). Choose style, players or trio, settings (energy, busy, chords, loose, lay_back, bass, drums) \
and parts to match the feel. If it is piano alone, the band is bass and drums that fit what his left hand does; switch other parts off unless they are heard. Say in two sentences what it is and how the band will play it."""
EARS = "Listen to the music in this video. Its title: {title}. Which song is it and who plays; which instruments are really heard; how fast in quarter notes a minute; straight or swung and how much; the groove; what the bass (or the left hand) and the drums do; how full or spare, how loud, and how it develops. Write none for what is not there."

_n = {"type": "number"}
_b = {"type": "boolean"}
_s = {"type": "string"}


def _object(**p: Any) -> dict:
    return {"type": "object", "properties": p}


SCHEMA = _object(
    say=_s, song_id=_s, search=_s, style=_s, tempo=_n, key=_s, mode={"type": "string", "enum": ["chart", "jam", "free"]}, trio=_s, bass_player=_s, drum_player=_s,
    settings=_object(energy=_n, busy=_n, follow=_n, fills=_n, answers=_n, accents=_n, chords=_n, loose=_n, lay_back=_n, swing=_n, bass=_s, drums=_s,
                     trade={"type": "integer"}, interplay=_b, drive=_b),
    parts={"type": "array", "items": _object(slot=_s, on=_b, volume=_n)}, director=_object(initiative=_n, risk=_n, memory=_n, space=_n), ai=_b,
    build=_object(minutes=_n, energy=_n), idea=_object(**{k: v for k, v in IDEA.items() if k not in ("phrase", "change")}),
    original=_object(title=_s, key=_s, meter={"type": "integer"}, bars={"type": "array", "items": _s}),
    transport={"type": "string", "enum": ["start", "stop"]}, remember=_s, save_as=_s, recall=_s, undo=_b) | {"required": ["say"]}


HEARD = _object(song=_s, players=_s, instruments=_s, tempo=_n, feel=_s, groove=_s, bass_or_left_hand=_s, drums=_s, touch_and_density=_s, development=_s) | {"required": ["song", "instruments", "tempo", "feel", "groove"]}


def _dict(got: Any) -> dict:
    if not isinstance(got, dict):
        raise ValueError("not an answer")
    return got


def main() -> None:
    os.nice(10)
    out: dict[str, Any] = {}
    try:
        job, secret = json.load(sys.stdin), key()
        if not secret:
            raise PermissionError("There is no Gemini key in the Keychain.")
        if "video" in job:                       # Google opens the link itself
            what = [{"type": "video", "uri": job["video"], "resolution": "low"}, {"type": "text", "text": EARS.format(title=job.get("title") or "unknown")}]
            out["reply"], out["cost"] = ask(what, secret, "You are a jazz musician with perfect ears.", HEARD, _dict, most=700, wait=40)
        else:
            out["reply"], out["cost"] = ask(job, secret, BRIEF + (RECORDING if "recording" in job else ""), SCHEMA, _dict, most=1200, wait=15)
    except Exception as exc:  # noqa: BLE001 - said on the page; the band plays on
        out["problem"] = trouble(exc)
    print(json.dumps(out), flush=True)


if __name__ == "__main__":
    main()
