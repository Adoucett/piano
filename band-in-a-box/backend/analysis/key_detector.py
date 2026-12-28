"""Krumhansl-Schmuckler key detection on a rolling pitch-class histogram."""
from __future__ import annotations

from typing import Iterable

import numpy as np


_PITCH_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

# Krumhansl & Kessler key profiles (major / minor)
_MAJOR = np.array(
    [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
)
_MINOR = np.array(
    [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
)


def _correlate(x: np.ndarray, y: np.ndarray) -> float:
    if np.all(x == 0) or np.all(y == 0):
        return 0.0
    xm = x - x.mean()
    ym = y - y.mean()
    denom = float(np.sqrt((xm * xm).sum() * (ym * ym).sum()))
    if denom == 0:
        return 0.0
    return float((xm * ym).sum() / denom)


def detect_key(pitch_weights: Iterable[tuple[int, float]]) -> str | None:
    """Return key name like 'C major' or 'A minor' from (midi_pitch, weight) pairs.

    Weight is typically duration in beats or seconds.
    """
    hist = np.zeros(12, dtype=np.float64)
    total = 0.0
    for p, w in pitch_weights:
        if w <= 0:
            continue
        hist[int(p) % 12] += float(w)
        total += float(w)
    if total <= 0:
        return None

    best_corr = -2.0
    best_label: str | None = None
    for root in range(12):
        rolled_major = np.roll(_MAJOR, root)
        rolled_minor = np.roll(_MINOR, root)
        cmaj = _correlate(hist, rolled_major)
        cmin = _correlate(hist, rolled_minor)
        if cmaj > best_corr:
            best_corr = cmaj
            best_label = f"{_PITCH_NAMES[root]} major"
        if cmin > best_corr:
            best_corr = cmin
            best_label = f"{_PITCH_NAMES[root]} minor"
    return best_label
