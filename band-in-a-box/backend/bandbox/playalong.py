"""A silent rehearsal with a recording: the band plays the tune along the recording's own
course, with the melody that was heard as the pianist. Says how well it all agrees.

    python -m backend.bandbox.playalong "https://www.youtube.com/watch?v=..." [--song ID]

Nothing sounds and nothing goes to Logic. What was heard stays in data/bandbox (never in the repository).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

import numpy as np

from ..engine.genres import GENRES
from ..engine.harmony import harmony_of
from ..analysis.changes import parse_chord_symbol
from ..engine.style_reactive import Tweaks
from . import replay, takes
from .mixer import strips_for
from .recording import Laid, lay
from .songs import HOME, ROOT, Library


def beats_in(heard: dict, laid: Laid) -> np.ndarray:
    """When every beat of the recording falls, counted at the true speed, from its first whole bar."""
    beats = np.array(heard["beats"])
    if laid.times == 0.5:
        return beats[laid.first * heard["meter"]::2]
    if laid.times == 2:
        return np.interp(np.arange(0, len(beats) - 1, 0.5), np.arange(len(beats)), beats)
    return beats


def melody_in_beats(heard: dict, laid: Laid) -> list[tuple[float, int, float]]:
    """The melody as (beat, pitch, beats long) from the first whole bar."""
    beats = beats_in(heard, laid)
    at = lambda t: float(np.interp(t, beats, np.arange(len(beats))))
    return [(at(t), p, max(0.1, at(t + d) - at(t))) for t, p, d in heard.get("melody") or () if beats[0] - 0.05 <= t < beats[-1]]


def rehearse(song: dict, heard: dict, laid: Laid, genre: str, tweaks: dict, players: dict) -> dict:
    """The take of the band playing along, in virtual time."""
    meter, beats = heard["meter"], beats_in(heard, laid)
    spb = float(np.polyfit(np.arange(len(beats)), beats, 1)[0])
    n = min(len(laid.path), (len(beats) - 1) // meter)
    bars = [song["bars"][b] for b in laid.path[:n]]
    hints = [{"section": "", "start": i == 0 or b != laid.path[i - 1] + 1, "bass": "auto", "drums": "auto", "lift": 0.0, "home": bars[-1].split()[0]} for i, b in enumerate(laid.path[:n])]
    start = 10.0
    play = {"op": "play", "bars": bars, "hints": hints, "where": list(range(n)), "meter": meter, "chorus": n, "lead_in": 0, "last": n, "genre": genre, "rev": 1, "level": 0.85,
            "bpm": round(60 / spb), "count_in": 0, "climb": 0, "at": 0, "seed": 1, "strips": [asdict(s) for s in strips_for(GENRES[genre], False)],
            "players": players, "tweaks": asdict(Tweaks()) | {"follow_chords": False, "interplay": True, "drive": True} | tweaks}
    items = [{"n": 0, "k": "in_open", "t": start - 1, "name": "The recording"}, {"n": 1, "k": "cmd", "t": start - 0.05, "c": play}]
    pace = 60 / play["bpm"]
    for q, p, long in melody_in_beats(heard, laid):
        if q < n * meter:
            items += [{"n": 0, "k": "in", "t": start + q * pace, "raw": [144, p + shift_down(laid), 76]},
                      {"n": 0, "k": "in", "t": start + (q + long) * pace, "raw": [128, p + shift_down(laid), 0]}]
    items.sort(key=lambda i: i["t"])
    for i, it in enumerate(items):
        it["n"] = i
    take = {"schema": takes.SCHEMA, "version": takes.VERSION, "uuid": "rehearsal", "created": "2026-01-01T00:00:00+00:00", "complete": True, "problems": [], "t0": start - 1,
            "seconds": n * meter * pace + 4, "context": {"epoch": None, "play": None, "cmds": [], "controls": [], "keys": [], "stopped": None, "piano": None, "doubt": {}}, "items": items}
    return replay.replay(take)[0]


def shift_down(laid: Laid) -> int:
    """Everything is rehearsed in the chart's key."""
    return -laid.shift


def report(song: dict, heard: dict, laid: Laid, take: dict) -> dict:
    meter, beats = heard["meter"], beats_in(heard, laid)
    line = np.polyval(np.polyfit(np.arange(len(beats)), beats, 1), np.arange(len(beats)))
    spb = float(np.polyfit(np.arange(len(beats)), beats, 1)[0])
    spans, bass = replay._bar_spans(take), {}
    for i in take["items"]:
        if i["k"] == "on" and i["slot"] == "bass" and (b := replay._bar_at(spans, i["t"])) is not None:
            bass.setdefault(b, i["pitch"])
    counted = {0.5: 2, 1.0: 1, 2.0: 0.5}[laid.times]
    under = []
    for b, p in bass.items():
        k = int(laid.first + b * counted)
        if k < len(heard["bars"]) and (h := parse_chord_symbol(heard["bars"][k].split()[0])):
            under.append((p + laid.shift) % 12 in harmony_of(h).tones)
    tune = melody_in_beats(heard, laid)
    inside = []
    for q, p, _ in tune:
        b = int((q + 0.1) // meter)
        if b < len(laid.path):
            chords = song["bars"][laid.path[b]].split()
            c = parse_chord_symbol(chords[min(len(chords) - 1, int((q % meter) / meter * len(chords)))])
            if c:
                h = harmony_of(c)
                inside.append((p - laid.shift) % 12 in h.scale | h.tones)
    drums = Counter(i["slot"] for i in take["items"] if i["k"] == "on")
    share = lambda x: round(sum(x) / len(x), 2) if x else None
    m = replay.metrics(take)
    return {"tune": song["title"], "tempo": round(60 / spb, 1), "counted_as": heard["bpm"], "furthest_from_steady_beats": round(float(np.abs(beats - line).max() / spb), 2),
            "key_moved": laid.shift, "chord_roots_that_agree": laid.alike, "bars": len(laid.path), "goes_straight_on": share([b == (a + 1) % len(song["bars"]) for a, b in zip(laid.path, laid.path[1:])]),
            "melody_notes": len(tune), "melody_in_the_harmony": share(inside), "bass_fits_the_recording": share(under), "band_notes": dict(drums),
            "clashes_a_bar": m["clash_per_bar"], "swing": swing(heard, laid)}


def swing(heard: dict, laid: Laid) -> float | None:
    return (heard.get("swing_half") or [None])[0] if laid.times == 0.5 else heard.get("swing") if laid.times == 1 else None


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("link")
    a.add_argument("--song", help="songbook id; else the tune is looked for by the title")
    a.add_argument("--style", default="")
    a = a.parse_args()
    heard = None
    p = subprocess.run([sys.executable, "-m", "backend.bandbox.listen", a.link], cwd=ROOT, capture_output=True, text=True)
    for line in p.stdout.splitlines():
        e = json.loads(line)
        if "problem" in e:
            sys.exit(e["problem"])
        heard = e.get("heard", heard)
    if heard is None:
        sys.exit("Listening stopped before it was finished.")
    from .talk import find
    library = Library()
    id_ = a.song or next((r[0] for r in find(library.index(), heard["title"])), None)
    if not id_:
        sys.exit("That tune is not in the songbook.")
    song = library.get(id_)
    laid = lay(song["bars"], heard["bars"])
    genre = a.style if a.style in GENRES else song["genre"]
    s = swing(heard, laid)
    take = rehearse(song, heard, laid, genre, {"swing": s} if s else {}, {"bass": "conversationalist", "drums": "painter"})
    print(json.dumps(report(song, heard, laid, take), indent=1))
    print("saved in", takes.save(take, HOME / "rehearsals", song["title"]))


if __name__ == "__main__":
    main()


__all__ = ["beats_in", "melody_in_beats", "rehearse", "report", "swing"]
