"""Listen to a trio's record and measure how the bass and drums go about it, so that ours
can lean the same way.

    python -m backend.bandbox.study LINK-or-file [more ...] --base mehldau --name "My trio"

Keeps numbers about the playing and nothing else: no sound, no notes, no transcription.
Only what he hands it is opened; sound from a link goes into a temporary folder and is deleted.

What one mixed recording can tell, and what it cannot: the pulse, how much of it the bass and
the cymbal play, how alike the cymbal's bars are, where the off-beats lie, how the loudness
moves. Not who answers whom, held notes, or threes across the barline: those stay as they are
in the trio it starts from (``base``). The numbers are compared with the same measurement of
our own band's sound, because the ruler bends: a kick drum looks like a bass note to it.
"""
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

import numpy as np

from ..engine.musician import TRIOS, Personality, personality
from . import listen

FRAME = 1024
HIGH_HZ = (5500, 10500)
LAG = 4                          # frames the bass curve is late, measured on our own band


def _band(x: np.ndarray, hz: tuple[int, int]) -> np.ndarray:
    """How much new sound starts in every frame, in one band of frequencies."""
    window, frames = np.hanning(FRAME).astype(np.float32), listen._frames(x, FRAME, listen.HOP)
    a, z = (int(h * FRAME / listen.SR) for h in hz)
    level = np.concatenate([np.abs(np.fft.rfft(frames[i:i + 4096] * window, axis=1))[:, a:z + 1].sum(1) for i in range(0, len(frames), 4096)])
    level = np.log1p(30 * level / (np.percentile(level, 95) + 1e-9))
    return np.concatenate([[0, 0, 0], np.maximum(0, level[3:] - level[:-3])])


def _bass(x: np.ndarray) -> np.ndarray:
    """New bass notes. A note makes one pitch louder; a kick drum makes all of them louder,
    so what they all do together is taken away. A row every ``listen.HOP`` samples."""
    size, hop = 4096, 2 * listen.HOP
    window, frames = np.hanning(size).astype(np.float32), listen._frames(x, size, hop)
    pitches, freq = np.arange(28, 60), np.fft.rfftfreq(size, 1 / listen.SR)
    centre = 440 * 2 ** ((pitches - 69) / 12)
    take = np.zeros((len(freq), len(pitches)), np.float32)       # a string: its first three partials
    for k, share in ((1, 1.0), (2, 1.0), (3, 0.6)):
        take += share * np.exp(-0.5 * ((freq[:, None] - k * centre) / np.maximum(3.5, 0.02 * k * centre)) ** 2).astype(np.float32)
    level = np.concatenate([np.abs(np.fft.rfft(frames[i:i + 2048] * window, axis=1)) @ take for i in range(0, len(frames), 2048)])
    level = np.log1p(20 * level / (np.percentile(level.max(1), 90) + 1e-9))
    rise = np.maximum(0, level[4:] - level[:-4])
    rise = np.concatenate([np.zeros((4, len(pitches))), rise])
    one = np.maximum(0, rise.max(1) - 1.3 * np.median(rise, 1))
    return np.interp(np.arange(2 * len(one)) / 2, np.arange(len(one)), one)


def _starts(rise: np.ndarray, apart: int = 8) -> np.ndarray:
    """The frames where a note begins: tops of the curve that stand out from it."""
    wide = np.lib.stride_tricks.sliding_window_view(np.pad(rise, apart), 2 * apart + 1).max(1)
    return np.flatnonzero((rise >= wide) & (rise > max(0.12, 0.3 * np.percentile(rise, 98))))


def measure(x: np.ndarray, progress=lambda **k: None) -> dict[str, Any]:
    """What the recording says about the bass and drums."""
    h = listen.hear(x, progress)
    progress(step="players", text="Listening to the bass and the cymbals")
    bars, meter, fps = np.array(h["times"]), h["meter"], listen.SR / listen.HOP
    if meter == 4 and h["bpm"] < 100:            # a medium tune counted at half its speed?
        middle = (bars[:-1] + bars[1:]) / 2
        low = _starts(_bass(x), 10) / fps
        if len(low) / len(bars) > 6.2:           # nobody plays that much bass on a slow tune
            bars, h["bpm"] = np.sort(np.concatenate([bars, middle])), 2 * h["bpm"]
    if len(bars) < 16:
        raise listen.Unheard("That is too short to get to know anybody: sixteen bars at least.")

    def places(starts: np.ndarray) -> list[np.ndarray]:
        t = starts / fps
        return [(t[(t >= a - 0.03) & (t < z - 0.03)] - a) / (z - a) * meter for a, z in zip(bars, bars[1:])]

    low, high = places(_starts(_bass(x), 10) - LAG), places(_starts(_band(x, HIGH_HZ), 6))
    on_beat = lambda q: np.abs(q - np.round(q)) < 0.17
    covered = [len({int(round(v)) % meter for v in q[on_beat(q)]}) / meter for q in low]
    grid = np.zeros((len(high), 2 * meter))
    for row, q in zip(grid, high):
        row[np.unique((np.round(np.where(on_beat(q), np.round(q), np.floor(q) + 0.5) * 2)).astype(int) % (2 * meter))] = 1
    alike = np.mean([np.mean(a == b) for a, b in zip(grid, grid[2:])])
    every = np.concatenate(high) % 1
    late = every[(every > 0.42) & (every < 0.8)]
    loud = np.array([np.sqrt(np.mean(x[int(a * listen.SR):int(z * listen.SR)] ** 2) + 1e-12) for a, z in zip(bars, bars[1:])])
    db = 20 * np.log10(loud)
    slow = np.convolve(db, np.ones(8) / 8, "valid")
    return {"bpm": h["bpm"], "meter": meter, "bars": len(bars), "sure": round(h["sure"], 2),
            "bass_notes": round(float(np.mean([len(q) for q in low])) * 4 / meter, 2),
            "bass_beats": round(float(np.mean(covered)), 3),
            "bass_off": round(float(np.mean([(~on_beat(q)).sum() for q in low])) * 4 / meter, 2),
            "cymbal_notes": round(float(grid.sum(1).mean()) * 4 / meter, 2),
            "cymbal_alike": round(float(alike), 3),
            "swing": round(float(np.median(late)), 3) if len(late) >= 24 else None,
            "wave_db": round(float(np.percentile(slow, 95) - np.percentile(slow, 5)), 2)}


# What our ruler adds, from renders of our own band whose notes are known (28 December 2026).
# On those the bass came out right (correlation 0.97, 1.00 and 0.86 for notes, beats and
# off-beats). The cymbal did not (0.3 to 0.4), so it is shown but teaches nobody anything.
EXTRA_NOTES, EXTRA_OFF = 0.75, 0.85


# More than any of our basses ever showed (5.0 and 1.8): then it is hearing something else.
MOST_NOTES, MOST_OFF = 6.0, 2.6


def believable(m: dict) -> bool:
    """In a real mix the pianist's left hand can pass for a bass."""
    return m["bass_notes"] <= MOST_NOTES and m["bass_off"] <= MOST_OFF


def _clip(v: float, low: float, high: float) -> float:
    return round(max(low, min(high, float(v))), 2)


def learn(heard: list[dict], base: str = "mehldau", name: str = "") -> dict[str, Any]:
    """The trio of ``base``, its bass leaning the way it leans on these records."""
    if not heard:
        raise listen.Unheard("There was nothing to learn from.")
    if base not in TRIOS:
        raise listen.Unheard("There is no such trio to start from.")
    weight = [m["bars"] for m in heard]
    mean = lambda k: float(np.average([m[k] for m in heard], weights=weight))
    notes, beats, off = mean("bass_notes") - EXTRA_NOTES, mean("bass_beats"), max(0.0, mean("bass_off") - EXTRA_OFF)
    trio = TRIOS[base]
    bass, drums = personality("bass", trio.bass), personality("drums", trio.drums)
    name = name.strip()[:40] or f"Learned, from {trio.name.removeprefix('After ')}"
    straight = [m["swing"] for m in heard if m.get("swing")]
    pulse = "" if not straight else " Even eighths." if np.mean(straight) < 0.55 else " Swung eighths."
    feel = "walks" if beats > 0.8 else "breaks up the time" if beats > 0.55 else "leaves the time open"
    bass = replace(bass, name=name, about=f"Learned from records: {feel}, about {notes:.1f} notes a bar. The rest as {bass.name}.",
                   opens=_clip((0.72 - beats) / 0.22, -1, 1), busyness=_clip((notes - 3.2) / 4, -0.3, 0.3), risk=_clip((off - 0.5) * 0.9, -0.3, 0.8))
    drums = replace(drums, name=name, about=f"As {drums.name}: a record does not say enough about the drums yet.")
    return {"name": name, "about": f"Bass learned from {len(heard)} recording{'s' * (len(heard) > 1)}, {sum(weight)} bars: it {feel}, about {notes:.1f} notes a bar.{pulse} Drums as {drums.about[3:].split(':')[0]}, not from the record.",
            "base": base, "bass": asdict(bass), "drums": asdict(drums), "measured": heard}


def study(sources: list[str], base: str, name: str) -> dict[str, Any]:
    heard, failed = [], []
    for i, source in enumerate(sources):
        tell = lambda text, **k: listen.say(step="studying", text=f"{i + 1} of {len(sources)}: {text}")
        folder = Path(tempfile.mkdtemp(prefix="bandbox-"))
        try:
            tell("getting the sound")
            path, info = listen.fetch(source, folder) if source.startswith(("http://", "https://")) else (Path(source), {})
            m = measure(listen.decode(path), lambda text="", **k: tell(text[:1].lower() + text[1:]))
            if not believable(m):
                failed.append(f"{i + 1}: the bass could not be told from the piano's left hand ({m['bass_notes']:.0f} low notes a bar), so nothing was learned from it.")
                continue
            heard.append({"title": str(info.get("title") or Path(source).stem)[:120]} | m)
        except (listen.Unheard, OSError, ValueError, listen.subprocess.TimeoutExpired) as exc:
            failed.append(f"{i + 1}: {exc}")
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    if not heard:
        raise listen.Unheard("Nothing could be learned. " + " ".join(failed))
    return learn(heard, base, name) | {"failed": failed}


def main() -> None:
    p = argparse.ArgumentParser(prog="study", description="Learn how a trio's bass player goes about it from records you choose.")
    p.add_argument("sources", nargs="+")
    p.add_argument("--base", default="mehldau", choices=sorted(TRIOS))
    p.add_argument("--name", default="")
    a = p.parse_args()
    try:
        listen.say(learned=study(a.sources, a.base, a.name))
    except listen.Unheard as exc:
        listen.say(problem=str(exc))


if __name__ == "__main__":
    main()


__all__ = ["learn", "measure", "study"]
