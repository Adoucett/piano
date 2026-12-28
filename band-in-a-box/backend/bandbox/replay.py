"""Play a saved take again, in silence and faster than life: the same tune, commands and
piano, through today's band. For hearing what a change to the band does to a real session.

    python -m backend.bandbox.replay data/bandbox/takes/2026-...        # how close is it?
    python -m backend.bandbox.replay TAKE --player bass=driver --save data/bandbox/takes

Nothing is sent to Logic or to the speakers.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import Any

import mido

from ..analysis.changes import parse_chord_symbol
from ..engine.genres import GENRES
from ..engine.harmony import harmony_of
from ..engine.virtual_time import run_virtual
from ..midi.input_listener import MidiInputListener
from . import takes
from .band import BandProcess, _code_version
from .mixer import strips_for

SAME_S = 0.005                   # a planned note this close to where it was is the same note


def _heard(it: dict) -> dict:
    try:
        ev = MidiInputListener._to_event(mido.Message.from_bytes(it["raw"]))
    except ValueError:
        ev = None
    return (ev or {"kind": "other"}) | {"t_perf": it["t"], "raw": it["raw"]}


def _first_play(take: dict) -> tuple[list[dict], bool]:
    """The take's items, made to begin with a ``play``. True if that is the real one."""
    items, context = take["items"], take["context"]
    ops = [i["c"]["op"] for i in items if i["k"] == "cmd"]
    begun = context.get("play")
    if begun is None or context.get("stopped"):
        if "play" not in ops:
            raise ValueError("the band does not play in this take")
        return items, True
    bar = next((i for i in items if i["k"] == "bar"), None)
    if bar is None:
        return items, True
    play = dict(begun["c"])                      # already playing: come in at the first barline we have
    for c in (x["c"] for x in context["cmds"]):
        if c["op"] == "chart":
            play |= {k: v for k, v in c.items() if k not in ("op", "at")}
        elif c["op"] == "strips":
            play["strips"] = c["strips"]
        elif c["op"] == "strip":
            play["strips"] = [s | {k: v for k, v in c.items() if k in s} if s["slot"] == c["slot"] else s for s in play["strips"]]
        elif c["op"] == "tweaks":
            play["tweaks"] = play["tweaks"] | {k: v for k, v in c.items() if k != "op"}
        elif c["op"] == "player":
            play["players"] = {**play.get("players", {}), c["slot"]: c["who"]}
        elif c["op"] == "climb":
            play["climb"] = c["bpm"]
        elif c["op"] == "level":
            play["level"] = c["value"]
    play |= {"at": bar["bar"], "bpm": round(60 / bar["spb"]), "count_in": 0}
    start = {"n": -1, "k": "cmd", "t": bar["at"] - 0.05, "c": play}
    return sorted([start, *items], key=lambda i: (i["t"], i["n"])), False


def _changed(c: dict, players: dict[str, str], genre: str | None, interplay: bool | None = None) -> dict:
    c = dict(c)
    if interplay is not None and c["op"] == "play":
        c["tweaks"] = {**c["tweaks"], "interplay": interplay}
    if interplay is not None and c["op"] == "tweaks":
        c["interplay"] = interplay
    if c["op"] == "play" and players:
        c["players"] = {**c.get("players", {}), **players}
    if c["op"] == "player" and c["slot"] in players:
        c["who"] = players[c["slot"]]
    if genre and c["op"] in ("play", "chart"):
        if (GENRES[genre].meter or 4) != c["meter"]:
            raise ValueError(f"{genre} does not have {c['meter']} beats in a bar, as this take does")
        c["genre"] = genre
        if "strips" in c:
            c["strips"] = [asdict(s) for s in strips_for(GENRES[genre], False)]
    return c


async def _perform(take: dict, items: list[dict], early: float, players: dict, genre: str | None, interplay: bool | None) -> list[dict]:
    loop = asyncio.get_running_loop()
    band = BandProcess()
    band.mixer.silent = True
    band.rec.now = band.piano.now = loop.perf_counter
    band.rec("epoch", wall=0.0, code=_code_version(), replay=True)
    piano = take["context"].get("piano") or next((i for i in items if i["k"] in ("in_open", "in")), None)
    band.piano.name = "" if piano is None or piano["k"] == "in_lost" else piano.get("name") or "piano"
    for it in (*take["context"]["controls"], *take["context"]["keys"]):
        band.piano.hand_on(_heard(it))
    out: list[dict] = []
    for it in items:
        if it["k"] not in ("cmd", "in", "in_open", "in_lost"):
            continue
        first = it["k"] == "cmd" and it["c"]["op"] == "play"
        at = it["t"] - (early if first else 0.0)
        if at > loop.time():
            await asyncio.sleep(at - loop.time())
        if it["k"] == "cmd":
            await band.obey(_changed(it["c"], players, genre, interplay))
        elif it["k"] == "in":
            band.piano.hand_on(_heard(it))
        elif it["k"] == "in_open":
            band.piano.name = it["name"]
            band._found(it["name"], [])
        else:
            band.piano.name = ""
            band.piano.hand_on({"kind": "gone", "t_perf": it["t"]})
            band._found("", [])
        while band.rec.items:
            out += band.rec.take()
        while not band.out.empty():
            band.out.get_nowait()
    end = take["t0"] + take["seconds"]
    if end > loop.time():
        await asyncio.sleep(end - loop.time())
    await band.halt(now=True)
    while band.rec.items:
        out += band.rec.take()
    return out


def replay(take: dict, players: dict[str, str] | None = None, genre: str | None = None,
           interplay: bool | None = None) -> tuple[dict, dict]:
    """The take as the band plays it now, and how that compares: ``(take, report)``."""
    items, whole = _first_play(take)
    start = max(1.0, min(take["t0"], *(i["t"] for i in items if i["k"] == "cmd" and i["c"]["op"] == "play")) - 1.0)
    go = lambda early: run_virtual(_perform(take, items, early, players or {}, genre, interplay), start=start)
    out = go(0.0)
    # The first beat depends on how long starting took that day: put it where it was.
    was, now = (next((i["at"] for i in x if i["k"] == "bar"), None) for x in (take["items"], out))
    if was is not None and now is not None and abs(now - was) > 1e-4:
        out = go(now - was)
    buffer = takes.TakeBuffer(seconds=1e9, limit=10**9)
    buffer.add(out)
    new = buffer.snapshot()
    report = compare(take, new)
    epoch = take["context"].get("epoch") or next((i for i in take["items"] if i["k"] == "epoch"), None) or {}
    report |= {"from_the_start": whole, "same_code": epoch.get("code") == _code_version(), "complete": take["complete"],
               "changed": bool(players or genre or interplay is not None)}
    report["exact"] = bool(whole and take["complete"] and report["only_before"] == report["only_after"] == 0 and report["same"])
    return new, report


def _written(take: dict) -> dict[tuple, list[float]]:
    """Every note the band meant to play and did not take back, by what it is."""
    gone = {i["id"] for i in take["items"] if i["k"] == "dropped" and i["why"] in ("cancelled", "sounded already", "shaped")}
    out = defaultdict(list)
    for i in take["items"]:
        if i["k"] == "planned" and i["id"] not in gone:
            out[i["bar"], i["slot"], i["pitch"], i["vel"]].append(i["at"])
    return out


def compare(before: dict, after: dict) -> dict[str, Any]:
    a, b = _written(before), _written(after)
    same, by_slot = 0, Counter()
    for key in a.keys() | b.keys():
        x, y = sorted(a.get(key, ())), sorted(b.get(key, ()))
        i = j = 0
        while i < len(x) and j < len(y):
            if abs(x[i] - y[j]) <= SAME_S:
                same, i, j = same + 1, i + 1, j + 1
            else:
                by_slot[key[1]] += 1
                i, j = (i + 1, j) if x[i] < y[j] else (i, j + 1)
        by_slot[key[1]] += len(x) - i + len(y) - j
    total_a, total_b = (sum(map(len, v.values())) for v in (a, b))
    return {"before": total_a, "after": total_b, "same": same, "only_before": total_a - same, "only_after": total_b - same,
            "different_by_slot": {k: v for k, v in sorted(by_slot.items()) if v}}


# ----- the comparison lab ---------------------------------------------------------------
# Measuring one take played by different bands. The numbers describe the playing;
# whether it is good is for the ear. All times are on the take's own clock, so the
# band's notes and the piano both line up bar by bar.

HARMONY_SLOTS = ("bass", "keys", "keys2", "guitar", "pad", "lead")
COMP_SLOTS = ("keys", "keys2", "guitar", "pad")


def _play_bars(take: dict) -> list[str]:
    """The chords the band was given (the first ``play``)."""
    for x in (take["context"].get("play"), *(i for i in take["items"] if i["k"] == "cmd")):
        if x and x["c"].get("op") == "play" and x["c"].get("bars"):
            return list(x["c"]["bars"])
    return []


def _bar_spans(take: dict) -> list[tuple[float, float, int]]:
    """``(start, end, source bar)`` for each bar that played, on the take's clock."""
    bars = [i for i in take["items"] if i["k"] == "bar"]
    out = []
    for i, b in enumerate(bars):
        end = bars[i + 1]["at"] if i + 1 < len(bars) else b["at"] + b["spb"] * b["meter"]
        out.append((b["at"], end, b["bar"]))
    return out


def _bar_at(spans: list[tuple[float, float, int]], t: float) -> int | None:
    for a, z, _ in spans:
        if a - 0.02 <= t < z - 0.02:           # a note just ahead of the beat belongs to the bar it leads
            return spans.index((a, z, _))
    return None


def _piano_spans(take: dict) -> list[tuple[int, float, float]]:
    """``(pitch, on, off)`` for every piano note in the take."""
    held: dict[int, float] = {}
    out: list[tuple[int, float, float]] = []
    end = take["t0"] + take["seconds"]
    for it in take["items"]:
        if it["k"] == "in":
            try:
                m = mido.Message.from_bytes(bytes(it["raw"]))
            except (ValueError, TypeError):
                continue
            if m.type == "note_on" and m.velocity > 0:
                held[m.note] = it["t"]
            elif m.type in ("note_off", "note_on"):
                t0 = held.pop(m.note, None)
                if t0 is not None:
                    out.append((m.note, t0, it["t"]))
        elif it["k"] == "in_lost":
            for p, t0 in held.items():
                out.append((p, t0, it["t"]))
            held = {}
    for p, t0 in held.items():
        out.append((p, t0, end))
    return out


def metrics(take: dict) -> dict[str, Any]:
    """Describe how the band played this take: density, variety, harmony fit,
    doubling, where it sat against the pianist, how it answered his busyness, timing."""
    items = take["items"]
    spans = _bar_spans(take)
    n_bars = max(1, len(spans))
    ons = [i for i in items if i["k"] == "on"]
    planned = [i for i in items if i["k"] == "planned"]
    bars = _play_bars(take)

    # how much each plays, and how much it repeats itself bar to bar
    per_slot: dict[str, list[tuple[int, ...]]] = defaultdict(list)
    shape: dict[tuple[str, int], list[int]] = defaultdict(list)
    for i in ons:
        b = _bar_at(spans, i["t"])
        if b is not None:
            shape[i["slot"], b].append(i["pitch"])
    for (slot, _), ps in shape.items():
        per_slot[slot].append(tuple(sorted(ps)))
    by_slot = {s: round(sum(len(x) for x in v) / n_bars, 2) for s, v in sorted(per_slot.items())}
    variety = {s: round(len(set(v)) / max(1, len(v)), 2) for s, v in sorted(per_slot.items())}

    # notes that fall outside the chord of their bar (bass and the chording parts)
    oh_total = oh_out = 0
    for i in planned:
        if i["slot"] not in HARMONY_SLOTS or not bars:
            continue
        chord = parse_chord_symbol(bars[i["bar"] % len(bars)].split()[0])
        if chord is None:
            continue
        oh_total += 1
        oh_out += (i["pitch"] % 12) not in harmony_of(chord).scale

    # two chording notes at the same pitch in one bar: thin, wasted doubling
    doubled_total = doubled = 0
    pots: dict[tuple[int, str], list[int]] = defaultdict(list)
    for i in planned:
        if i["slot"] in COMP_SLOTS:
            pots[i["bar"], i["slot"]].append(i["pitch"])
    for ps in pots.values():
        doubled_total += len(ps)
        doubled += len(ps) - len(set(ps))

    # band notes landing within a semitone of a key the pianist is holding
    piano = _piano_spans(take)
    clash = 0
    band_notes = 0
    for i in ons:
        if i["slot"] == "drums":
            continue
        band_notes += 1
        if any(abs(p - i["pitch"]) <= 1 for p, a, z in piano if a - 0.03 <= i["t"] < z + 0.25):
            clash += 1

    # does the band play more where the pianist plays more?
    piano_per_bar: Counter = Counter()
    band_per_bar: Counter = Counter()
    for p, a, _ in piano:
        b = _bar_at(spans, a)
        if b is not None:
            piano_per_bar[b] += 1
    for i in ons:
        if i["slot"] == "drums":
            continue
        b = _bar_at(spans, i["t"])
        if b is not None:
            band_per_bar[b] += 1
    response = None
    busy = sorted(piano_per_bar, key=lambda b: piano_per_bar[b])
    if len(busy) >= 6:
        third = max(1, len(busy) // 3)
        quiet = sum(band_per_bar.get(b, 0) for b in busy[:third]) / third
        loud = sum(band_per_bar.get(b, 0) for b in busy[-third:]) / third
        response = round(loud - quiet, 2)

    timing = next((i.get("timing") for i in reversed(items) if i["k"] == "stopped"), None) or {}
    return {
        "bars": n_bars,
        "notes_per_bar": round(len(ons) / n_bars, 2),
        "by_slot": by_slot,
        "variety": variety,
        "out_of_harmony": round(oh_out / oh_total, 3) if oh_total else None,
        "doubled": round(doubled / doubled_total, 3) if doubled_total else None,
        "clash_per_bar": round(clash / n_bars, 2),
        "response": response,
        "late_p50": timing.get("late_p50"),
        "late_p99": timing.get("late_p99"),
        "build_p50": timing.get("build_p50"),
    }


def compare_setups(take: dict, setups: dict[str, dict], folder: Path | None = None) -> dict[str, dict]:
    """Play one take through several bands and measure each. ``setups`` maps a name
    to :func:`replay` keyword arguments. ``folder``: also save each as MIDI to judge by ear.
    The take itself is reported as ``recorded``."""
    out: dict[str, dict] = {"recorded": {"metrics": metrics(take)}}
    for name, kw in setups.items():
        new, report = replay(take, **kw)
        entry: dict[str, Any] = {"report": report, "metrics": metrics(new)}
        if folder is not None:
            entry["saved"] = str(takes.save(new, folder, f"lab-{name}"))
        out[name] = entry
    return out


def _lab_table(result: dict[str, dict]) -> str:
    cols = ("notes_per_bar", "out_of_harmony", "doubled", "clash_per_bar", "response", "late_p99")
    head = f"{'setup':16s} " + " ".join(f"{c:>15s}" for c in cols)
    rows = [head, "-" * len(head)]
    for name, entry in result.items():
        m = entry["metrics"]
        rows.append(f"{name:16s} " + " ".join(f"{('' if m.get(c) is None else m[c]):>15}" for c in cols))
    return "\n".join(rows)


def main() -> None:
    p = argparse.ArgumentParser(prog="replay", description="Play a saved take through the band again, silently.")
    p.add_argument("take", type=Path)
    p.add_argument("--player", action="append", default=[], metavar="SLOT=WHO", help="someone else on an instrument")
    p.add_argument("--genre", choices=sorted(GENRES), help="the same tune in another style")
    p.add_argument("--interplay", choices=("on", "off"), help="with or without the musicians playing to each other")
    p.add_argument("--save", type=Path, metavar="FOLDER", help="keep the result as a take of its own")
    p.add_argument("--metrics", action="store_true", help="also describe the playing in numbers")
    p.add_argument("--lab", type=Path, metavar="FOLDER", help="compare several bands on this take, saving each as MIDI there")
    a = p.parse_args()
    take = takes.load(a.take)
    players = dict(x.split("=", 1) for x in a.player)
    if a.lab:
        setups = {"as-is": {}, "interplay-on": {"interplay": True}, "interplay-off": {"interplay": False}}
        if players:
            setups["new-players"] = {"players": players}
        if a.genre:
            setups[f"as-{a.genre}"] = {"genre": a.genre}
        result = compare_setups(take, setups, a.lab)
        print(_lab_table(result))
        return
    new, report = replay(take, players, a.genre, None if a.interplay is None else a.interplay == "on")
    print(json.dumps(report, indent=1))
    if a.metrics:
        print(json.dumps(metrics(new), indent=1))
    if a.save:
        print(takes.save(new, a.save, "replay"))


if __name__ == "__main__":
    main()


__all__ = ["compare", "compare_setups", "metrics", "replay"]
