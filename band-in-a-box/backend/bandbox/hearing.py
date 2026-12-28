"""Everything he plays, bar by bar, written so that a language model can read it: every
note with its place, touch and length, the pedal, and what the bass and chords did
under it. He asked for all of it to be sent. Read from the recording; nothing waits for this."""
from __future__ import annotations

from collections import deque

NAMES = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
EARLY = 0.15                     # beats: a note this close before a barline belongs to the bar after it


def name(pitch: int) -> str:
    return f"{NAMES[pitch % 12]}{pitch // 12 - 1}"


class Hearing:
    def __init__(self) -> None:
        self.bars: deque[tuple[int, float, float, int]] = deque(maxlen=400)       # bar, when, seconds a beat, beats
        self.his: deque[list] = deque(maxlen=12000)      # [when, pitch, touch, until]
        self.band: deque[tuple[float, str, int]] = deque(maxlen=6000)
        self.pedal: deque[tuple[float, bool]] = deque(maxlen=3000)
        self._down: dict[int, list] = {}

    def add(self, items: list[dict]) -> None:
        for it in items:
            k = it["k"]
            if k == "in" and len(it["raw"]) == 3:
                kind, a, b = it["raw"][0] & 0xF0, it["raw"][1], it["raw"][2]
                if kind == 0x90 and b:
                    self._down[a] = note = [it["t"], a, b, None]
                    self.his.append(note)
                elif kind in (0x80, 0x90):
                    if a in self._down:
                        self._down.pop(a)[3] = it["t"]
                elif kind == 0xB0 and a == 64 and (not self.pedal or self.pedal[-1][1] != (b >= 64)):
                    self.pedal.append((it["t"], b >= 64))
            elif k == "on" and it.get("id") is not None and it["slot"] not in ("drums", "perc"):
                self.band.append((it["t"], it["slot"], it["pitch"]))
            elif k == "bar":
                self.bars.append((it["bar"], it["at"], it["spb"], it["meter"]))
            elif k == "stopped" or k == "cmd" and it["c"].get("op") == "play":
                self.bars.clear()                # bar numbers begin again; what he played stays

    def read(self, most: int, lead: int = 0) -> list[dict]:
        """The last bars. Notes are "beat name touch length", beats counted from 0."""
        out = []
        for bar, at, spb, meter in list(self.bars)[-most:]:
            a, z = at - EARLY * spb, at + (meter - EARLY) * spb
            place = lambda t: f"{max(-EARLY, (t - at) / spb):.2f}"
            notes = [f"{place(t)} {name(p)} {v} {f'{(end - t) / spb:.2f}' if end else 'held'}" for t, p, v, end in self._since(self.his, a) if t < z]
            row: dict = {"bar": bar - lead + 1, "he": notes}
            if pedal := [f"{place(x[0])} {'down' if x[1] else 'up'}" for x in self._since(self.pedal, a) if x[0] < z]:
                row["pedal"] = pedal
            for t, slot, p in self._since(self.band, a):
                if t < z:
                    row.setdefault(slot, []).append(f"{place(t)} {name(p)}")
            out.append(row)
        return out

    @staticmethod
    def _since(what: deque, t: float) -> list:
        """The end of it, from ``t`` on, without going through all of it."""
        out = []
        for x in reversed(what):
            if x[0] < t:
                break
            out.append(x)
        return out[::-1]


__all__ = ["Hearing", "name"]
