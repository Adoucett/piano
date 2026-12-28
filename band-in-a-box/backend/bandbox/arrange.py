"""Lay a song out for the band: introduction once, then choruses, each in its key.

The band plays a plain list of bars. ``where`` says, for every one of them, which
bar of the printed chart it is, so the app can follow along.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from ..analysis.changes import parse_chord_symbol
from ..engine.genres import DEFAULT, GENRES
from .songs import in_key

# Practising through the keys: how far to move after every chorus.
CYCLES = {"off": 0, "fourths": 5, "half-steps": 1, "whole-steps": 2, "minor-thirds": 3}
ENOUGH_BARS = 1500               # an hour or so; then it starts over


def arrange(song: dict, *, genre: str = DEFAULT, shift: int = 0, loop: tuple[int, int] | None = None,
            cycle: str = "off", choruses: int = 0) -> dict[str, Any]:
    n = len(song["bars"])
    a, z = (max(0, loop[0]), min(n, loop[1])) if loop else (0, n)
    if z <= a:
        a, z = 0, n
    intro = 0 if loop else min(int(song.get("intro") or 0), n - 1)
    step = CYCLES.get(cycle, 0)
    size = z - max(a, intro)
    turns = choruses or max(1, -(-ENOUGH_BARS // size))
    if step and not choruses:                        # come out where it went in
        turns = -(-turns // 12) * 12

    printed: list[dict] = []
    seen: dict[int, int] = {}
    bars: list[str] = []
    where: list[int] = []
    keys: list[int] = []
    starts: set[int] = set()
    for turn in range(turns):
        move = (shift + step * turn) % 12
        if move not in seen:
            tonic, moved = in_key(song, move if move <= 6 else move - 12)
            seen[move] = len(printed)
            printed.append({"key": tonic, "minor": bool(song.get("minor")), "bars": moved})
        k = seen[move]
        first = a if turn == 0 else max(a, intro)
        starts.add(len(bars))
        for i in range(first, z):
            bars.append(printed[k]["bars"][i])
            where.append(i)
            keys.append(k)

    marks, given = song.get("marks") or {}, song.get("hints") or []
    # Phrases of eight, unless the chart says where its sections are.
    marked = {int(k) for k in marks if marks[k]}
    if len(marked) < 2 and size % 8 == 0:
        marked |= set(range(max(a, intro), z, 8))
    hints, name = [], ""
    for i, at in enumerate(where):
        name = marks.get(str(at), name)
        h = given[at] if at < len(given) else {}
        hints.append({"section": name, "start": i in starts or at in marked,
                      "bass": h.get("bass", "auto"), "drums": h.get("drums", "auto"), "lift": h.get("lift", 0.0)})
    g = GENRES.get(genre, GENRES[DEFAULT])
    homes = [_home(p) for p in printed]
    for h, k in zip(hints, keys):
        h["home"] = homes[k]
    return {"bars": bars, "hints": hints, "where": where, "keys": keys, "printed": printed, "chorus": size, "lead_in": intro - a if intro > a else 0,
            "meter": g.meter or int(song.get("meter") or 4), "last": len(bars) + 1 if choruses else None}


def _home(printed: dict) -> str:
    """The chord to end on: the tonic, as this tune likes to colour it."""
    tonic = printed["key"]
    at_home = [c for b in printed["bars"] for c in b.split()
               if (p := parse_chord_symbol(c)) and p.root == tonic and not p.bass and p.quality.startswith("m") == (printed["minor"] or p.quality.startswith("maj"))]
    return Counter(at_home).most_common(1)[0][0] if at_home else tonic + ("m6" if printed["minor"] else "6")


def bar_of(plan: dict, at: int) -> int:
    """The first bar to play that shows printed bar ``at``."""
    return next((i for i, w in enumerate(plan["where"]) if w >= at), 0)


__all__ = ["CYCLES", "arrange", "bar_of"]
