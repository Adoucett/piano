"""A recording laid against its written chart: which bar of the tune is being played
when, in which key, and whether the beat was counted at the right speed."""
from __future__ import annotations

import re
from typing import NamedTuple

import numpy as np

STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
JUMP, SLIP = 2.2, 1.1            # what going back to the top, or a bar too many or too few, costs in bars that fit


class Laid(NamedTuple):
    shift: int                   # half steps from the chart to the recording, -5..6
    times: float                 # the true tempo against the one that was counted: 0.5, 1 or 2
    alike: float                 # share of the bars whose chords agree, 0..1
    path: list[int]              # the chart's bar for every bar of the recording, at the true tempo
    first: int                   # the counted bar the first of those begins at


def _chord(c: str) -> tuple[int, int] | None:
    m = re.match(r"([A-G])([b#]?)(.*)", c)
    if not m:
        return None
    rest = m[3].split("/")[0]
    kind = 2 if re.match(r"(m7b5|h|dim|o|°)", rest) else 1 if re.match(r"(m(?!aj)|-)", rest) else 0
    return (STEPS[m[1]] + (m[2] == "#") - (m[2] == "b")) % 12, kind


def _halves(bars: list[str]) -> np.ndarray:
    """(root, kind) for the two halves of every bar."""
    out, was = [], (0, 0)
    for b in bars:
        got = [x for c in b.split() if (x := _chord(c))] or [was]
        out.append([got[0], got[len(got) // 2] if len(got) > 1 else got[0]])
        was = got[-1]
    return np.array(out).reshape(-1, 2, 2)


def _lay(chart: np.ndarray, heard: np.ndarray, shift: int) -> tuple[float, list[int]]:
    n, m = len(heard), len(chart)
    root = (chart[None, :, :, 0] + shift) % 12 == heard[:, None, :, 0]
    fit = (root * (0.75 + 0.25 * (chart[None, :, :, 1] == heard[:, None, :, 1]))).mean(-1)
    total, came = fit[0].copy(), []
    for i in range(1, n):
        ways = np.stack([np.roll(total, 1), total - SLIP, np.roll(total, 2) - SLIP])
        ways[0, 0] = total[-1]
        best = ways.argmax(0)
        value, start = ways[best, np.arange(m)], (np.arange(m) - np.array([1, 0, 2])[best]) % m
        far = int(total.argmax())                # from anywhere to anywhere: a repeat, a solo on one section
        leap = total[far] - JUMP > value
        value, start = np.where(leap, total[far] - JUMP, value), np.where(leap, far, start)
        came.append(start)
        total = value + fit[i]
    path = [int(total.argmax())]
    for c in came[::-1]:
        path.append(int(c[path[-1]]))
    path = path[::-1]
    return float(total.max()) / n, path


def lay(chart: list[str], heard: list[str]) -> Laid:
    """The best way to lay the recording along the chart."""
    c, h = _halves(chart), _halves(heard)
    ways = [(1.0, 0, h)]
    if len(h) >= 16:
        for first in (0, 1):                     # counted twice too fast: two bars are one
            pairs = h[first:first + (len(h) - first) // 2 * 2].reshape(-1, 2, 2, 2)
            ways.append((0.5, first, pairs[:, :, 0]))
    ways.append((2.0, 0, np.repeat(h.reshape(-1, 1, 2), 2, axis=1)))
    best: tuple[float, Laid] | None = None
    for times, first, rows in ways:
        for shift in range(-5, 7):
            score, path = _lay(c, rows, shift)
            score -= 0.03 * (times != 1)
            if best is None or score > best[0]:
                root = (c[path, :, 0] + shift) % 12 == rows[:, :, 0]
                best = score, Laid(shift, times, round(float(root.mean()), 3), path, first)
    return best[1]


__all__ = ["Laid", "lay"]
