"""Onset-autocorrelation tempo estimation for freeform recordings."""
from __future__ import annotations

from typing import Iterable

import numpy as np


def estimate_bpm(onsets_ms: Iterable[float], min_bpm: float = 50.0, max_bpm: float = 200.0) -> float:
    """Estimate tempo (BPM) from a sequence of note onset timestamps in ms.

    Strategy: build a low-resolution onset envelope, autocorrelate, and pick
    the lag (in the BPM range) with the strongest periodicity. Falls back to
    median-IOI if there aren't enough onsets.
    """
    arr = np.array(sorted(set(float(x) for x in onsets_ms)), dtype=np.float64)
    if arr.size < 2:
        return 92.0
    if arr.size < 6:
        iois = np.diff(arr)
        med = float(np.median(iois))
        if med <= 0:
            return 92.0
        bpm = 60_000.0 / med
        return float(_fold_into_range(bpm, min_bpm, max_bpm))

    bin_ms = 10.0
    duration_ms = float(arr[-1] - arr[0]) + 1.0
    n_bins = int(duration_ms / bin_ms) + 1
    envelope = np.zeros(n_bins, dtype=np.float64)
    indices = ((arr - arr[0]) / bin_ms).astype(int)
    envelope[indices] = 1.0

    envelope = envelope - envelope.mean()
    ac = np.correlate(envelope, envelope, mode="full")
    ac = ac[ac.size // 2:]
    ac[0] = 0.0

    min_lag = int((60_000.0 / max_bpm) / bin_ms)
    max_lag = int((60_000.0 / min_bpm) / bin_ms)
    max_lag = min(max_lag, ac.size - 1)
    if max_lag <= min_lag:
        return 92.0
    window = ac[min_lag:max_lag + 1]
    if not np.any(window > 0):
        return 92.0
    best = int(np.argmax(window)) + min_lag
    period_ms = best * bin_ms
    if period_ms <= 0:
        return 92.0
    return float(60_000.0 / period_ms)


def _fold_into_range(bpm: float, lo: float, hi: float) -> float:
    while bpm < lo:
        bpm *= 2.0
    while bpm > hi:
        bpm /= 2.0
    return bpm
