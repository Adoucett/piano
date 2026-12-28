"""Canonical chord classes and soft pitch-class likelihoods for live MIDI.

A jazz pianist playing with a band often omits roots (rootless voicings), adds
tensions (9, 11, 13), and plays melody/passing notes over the harmony. Rather
than committing to one hard chord symbol per segment, we score all 84
(root x quality) classes with a soft log-likelihood.
"""
from __future__ import annotations

import numpy as np

from ..analysis.changes import parse_chord_symbol
from ..engine.harmony import harmony_of, plain_symbol

QUALITIES = ("maj", "min", "dom", "hdim", "dim", "sus", "aug")
N_QUAL = len(QUALITIES)
N_CHORDS = 12 * N_QUAL  # 84 canonical (root, quality) classes

Q_MAJ, Q_MIN, Q_DOM, Q_HDIM, Q_DIM, Q_SUS, Q_AUG = range(N_QUAL)

_NOTE_NAMES = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")


def chord_id(root_pc: int, qual: int) -> int:
    return (root_pc % 12) * N_QUAL + qual


def split_chord_id(cid: int) -> tuple[int, int]:
    return cid // N_QUAL, cid % N_QUAL


def transpose_chord_id(cid: int, shift: int) -> int:
    r, q = cid // N_QUAL, cid % N_QUAL
    return ((r + shift) % 12) * N_QUAL + q


def chord_name(cid: int) -> str:
    r, q = split_chord_id(cid)
    suffix = ("", "m", "7", "m7b5", "dim7", "7sus", "aug")[q]
    return _NOTE_NAMES[r] + suffix


def symbol_to_chord_id(symbol: str) -> int | None:
    """Map a chord symbol string to one of the 84 canonical chord IDs."""
    parsed = parse_chord_symbol(plain_symbol(symbol))
    if parsed is None:
        return None
    h = harmony_of(parsed)
    q = parsed.quality.lower()

    if "dim" in q:
        qual = Q_DIM
    elif h.third == 3 and h.fifth == 6:
        qual = Q_HDIM
    elif h.third == 3:
        qual = Q_MIN
    elif h.third in (2, 5):
        qual = Q_SUS
    elif h.dominant:
        qual = Q_DOM
    elif h.fifth == 8 and h.seventh != 10:
        qual = Q_AUG
    else:
        qual = Q_MAJ
    return chord_id(h.root, qual)


def _build_templates() -> tuple[np.ndarray, np.ndarray]:
    """Build (84, 12) pitch-class weight templates and (84, 12) bass-bonus tables.

    Weights are designed for jazz voicings (including rootless 3-5-7-9):
    - Guide tones (3rd, 7th) carry the strongest positive signal.
    - Root and 5th are positive, but missing root is not penalized.
    - Natural tensions / scale tones are mildly positive.
    - Clashing tones (wrong 3rd, wrong 7th, avoid notes) are negative.
    """
    # Relative intervals (0..11) -> weight for each quality class
    #                 0     1     2     3     4     5     6     7     8     9    10    11
    base = np.array([
        # MAJ: R, b9, 9, b3(clash), 3, 11(avoid), #11, 5, b6, 6/13, b7(clash), 7
        [ 1.1, -1.2,  0.45, -1.4,  1.5, -0.5,  0.25,  0.75, -1.0,  0.55, -1.2,  1.35],
        # MIN: R, b9, 9, b3, 3(clash), 11, b5, 5, b6, 6/13, b7, 7(mmaj)
        [ 1.1, -1.2,  0.45,  1.5, -1.4,  0.45, -0.9,  0.75, -0.5,  0.45,  1.35, -0.35],
        # DOM: R, b9, 9, #9, 3, 11(avoid), #11, 5, b13, 13, b7, 7(clash)
        [ 1.0,  0.15, 0.4,  0.1,   1.55, -0.6, 0.25,  0.65,  0.15, 0.45,  1.55, -1.45],
        # HDIM: R, b9, 9, b3, 3(clash), 11, b5, 5(clash), b6, 6, b7, 7(clash)
        [ 1.0, -0.4,  0.35,  1.45, -1.4, 0.45,  1.55, -1.1,  0.35, -0.7,  1.4,  -1.3],
        # DIM: R, b9, 9, b3, 3(clash), 11, b5, 5(clash), b6, bb7(6), b7, 7
        [ 1.1, -0.9,  0.25,  1.45, -1.3, 0.25,  1.45, -1.1,  0.25,  1.45, -0.9,  0.15],
        # SUS: R, b9, 9, b3(clash), 3, 4(sus), #11, 5, b6, 13, b7, 7(clash)
        [ 1.1, -0.9,  0.55, -1.2, -0.35, 1.55, -0.9,  0.85, -0.8,  0.45,  1.35, -0.9],
        # AUG: R, b9, 9, b3(clash), 3, 11, #11, 5(clash), #5, 6, b7, 7
        [ 1.1, -1.0,  0.35, -1.3,  1.5, -0.7,  0.35, -1.1,  1.55, -0.6, -0.6,   0.7],
    ], dtype=np.float32)

    # Normalize each row to zero-mean, unit-L2 so no quality has an unfair prior
    base = base - base.mean(axis=1, keepdims=True)
    base = base / np.linalg.norm(base, axis=1, keepdims=True)

    # Bass bonus: when a low note is played, it often matches root (or 5th/3rd)
    bass_rel = np.array([
        [0.45, -0.2, 0.0, -0.2, 0.15, -0.1, -0.1, 0.15, -0.15, 0.05, -0.2, 0.05],  # MAJ
        [0.45, -0.2, 0.0, 0.15, -0.2, 0.0, -0.15, 0.15, -0.1, 0.05, 0.05, -0.1],   # MIN
        [0.45, -0.1, 0.0, -0.1, 0.15, -0.1, -0.05, 0.15, -0.05, 0.05, 0.1, -0.2],  # DOM
        [0.45, -0.15, 0.0, 0.15, -0.2, 0.0, 0.15, -0.2, 0.0, -0.1, 0.1, -0.2],     # HDIM
        [0.35, -0.15, 0.0, 0.30, -0.2, 0.0, 0.30, -0.2, 0.0, 0.30, -0.15, -0.1],   # DIM (symmetric)
        [0.45, -0.15, 0.05, -0.2, -0.1, 0.15, -0.15, 0.15, -0.15, 0.0, 0.1, -0.15],# SUS
        [0.40, -0.15, 0.0, -0.2, 0.25, -0.1, 0.0, -0.2, 0.25, -0.1, -0.1, 0.0],    # AUG
    ], dtype=np.float32)

    templates = np.zeros((N_CHORDS, 12), dtype=np.float32)
    bass_bonus = np.zeros((N_CHORDS, 12), dtype=np.float32)
    for r in range(12):
        for q in range(N_QUAL):
            cid = chord_id(r, q)
            templates[cid] = np.roll(base[q], r)
            bass_bonus[cid] = np.roll(bass_rel[q], r)
    return templates, bass_bonus


TEMPLATES, BASS_BONUS = _build_templates()

# Precomputed transposition table: TRANSPOSE_TABLE[shift, cid] -> transposed cid
TRANSPOSE_TABLE = np.array(
    [[transpose_chord_id(cid, s) for cid in range(N_CHORDS)] for s in range(12)],
    dtype=np.int16,
)

# Quality-class confusion similarity (used for soft n-gram/scoring fallbacks if needed)
QUALITY_PRIOR = np.array([0.0, 0.0, 0.0, -0.05, -0.08, -0.08, -0.15], dtype=np.float32)
CHORD_PRIOR = np.tile(QUALITY_PRIOR, 12)


def score_pitch_classes(pc_weights: np.ndarray, low_pc: int | None = None, low_weight: float = 0.0) -> tuple[np.ndarray, float]:
    """Compute soft log-likelihoods over all 84 chords plus an UNKNOWN baseline.

    ``pc_weights`` is a length-12 non-negative array of pitch-class weights.
    Returns ``(log_lik[84], unknown_ll)``.
    """
    total = float(pc_weights.sum())
    if total <= 1e-6:
        return np.zeros(N_CHORDS, dtype=np.float32), 0.0

    # L1-normalize pitch-class distribution; scale by evidence strength (capped so
    # long dense segments don't blow up log-likelihoods relative to short ones).
    p = (pc_weights / total).astype(np.float32)
    # Effective information scales gently with number of active pitch classes
    active = float(np.count_nonzero(p > 0.03))
    strength = min(4.8, 1.6 + 0.8 * min(active, 4.0))

    raw = TEMPLATES @ p
    if low_pc is not None and low_weight > 0.0:
        raw = raw + min(1.0, low_weight) * BASS_BONUS[:, low_pc]

    log_lik = strength * (raw + CHORD_PRIOR)

    # UNKNOWN baseline: calibrated to include the equivalent of an HMM transition
    # cost (~0.75/seg) so genuine catalogue matches accumulate positive LLR while
    # out-of-catalogue progressions stay negative.
    top_ll = float(log_lik.max())
    unknown_ll = (0.52 * top_ll - 0.45) if top_ll > 0.0 else -0.45
    return log_lik.astype(np.float32), float(unknown_ll)
