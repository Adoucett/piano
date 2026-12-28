"""Named jazz piano voicings for the comping engine.

Each voicing function takes a parsed chord plus a ``target_low`` MIDI pitch
that controls register placement and returns a sorted list of MIDI pitches
clamped to MIDI 24..96 (an honest piano range).

The six styles roughly cover the historical canon of solo / trio comping
language:

- :func:`shell_2`     — Bud Powell / Bill Evans 2-note shell (3 + 7)
- :func:`rootless_a`  — classic 4-note "A" voicing (Bill Evans LH)
- :func:`rootless_b`  — its inversion ("B" voicing) — alternate per bar
- :func:`drop_2`      — drop-2 close voicing (richer, longer notes)
- :func:`quartal`     — McCoy Tyner stacked-fourths
- :func:`powell`      — Bud Powell LH octaves + 2-note shell on top

The dispatcher :func:`get_voicing` looks up one of these by string name
(``VOICING_STYLES`` is the canonical list).
"""
from __future__ import annotations

from typing import Callable

from ..analysis import scales as scales_mod
from ..analysis.changes import ParsedChord
from .style_base import ChordKind, classify


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_MIDI_LOW = 24
_MIDI_HIGH = 96


def _root_pc(chord: ParsedChord) -> int | None:
    return scales_mod.root_to_pc(chord.root)


def _bass_pc(chord: ParsedChord) -> int | None:
    """Pitch class of the chord's actual bass (slash-aware)."""
    if chord.bass:
        pc = scales_mod.root_to_pc(chord.bass)
        if pc is not None:
            return pc
    return _root_pc(chord)


def _shape_for(kind: ChordKind, intervals: dict[ChordKind, list[int]]) -> list[int]:
    return list(intervals.get(kind, intervals["maj"]))


def _transpose_into_window(pitches: list[int], target_low: int, slack: int = 6) -> list[int]:
    """Octave-shift the whole voicing so its lowest pitch sits near
    ``target_low``. A small slack window avoids ping-ponging on borderline
    cases."""
    if not pitches:
        return pitches
    pitches = sorted(pitches)
    while pitches[0] < target_low - slack:
        pitches = [p + 12 for p in pitches]
    while pitches[0] > target_low + slack + 1:
        pitches = [p - 12 for p in pitches]
    return pitches


def _clamp(pitches: list[int]) -> list[int]:
    return sorted({max(_MIDI_LOW, min(_MIDI_HIGH, int(p))) for p in pitches})


# ---------------------------------------------------------------------------
# Interval tables (semitones above chord root)
# ---------------------------------------------------------------------------

# 4-note rootless "A" voicing: 3-5-7-9 family with idiomatic substitutions
# per chord kind (matches the published Bill Evans / Mark Levine catalog).
_A_INTERVALS: dict[ChordKind, list[int]] = {
    "maj":   [4, 7, 11, 14],   # 3 5 7 9
    "min":   [3, 7, 10, 14],   # b3 5 b7 9
    "dom":   [4, 9, 10, 14],   # 3 13 b7 9   (the "A voicing")
    "m7b5":  [3, 6, 10, 14],   # b3 b5 b7 9
    "dim7":  [3, 6, 9, 14],    # b3 b5 bb7 9
    "sus":   [5, 7, 10, 14],   # 4 5 b7 9
    "aug":   [4, 8, 10, 14],   # 3 #5 b7 9
}

# 4-note rootless "B" voicing — the inversion that voice-leads cleanly when
# alternated with A on consecutive ii-V or II-V-I chords.
_B_INTERVALS: dict[ChordKind, list[int]] = {
    "maj":   [11, 14, 4 + 12, 7 + 12],     # 7 9 3 5
    "min":   [10, 14, 3 + 12, 7 + 12],     # b7 9 b3 5
    "dom":   [10, 14, 4 + 12, 9 + 12],     # b7 9 3 13   (the "B voicing")
    "m7b5":  [10, 14, 3 + 12, 6 + 12],     # b7 9 b3 b5
    "dim7":  [9,  14, 3 + 12, 6 + 12],     # bb7 9 b3 b5
    "sus":   [10, 14, 5 + 12, 7 + 12],     # b7 9 4 5
    "aug":   [10, 14, 4 + 12, 8 + 12],     # b7 9 3 #5
}

# Close-position 4-note voicing (1-3-5-7) for drop-2.
_CLOSE_INTERVALS: dict[ChordKind, list[int]] = {
    "maj":  [0, 4, 7, 11],
    "min":  [0, 3, 7, 10],
    "dom":  [0, 4, 7, 10],
    "m7b5": [0, 3, 6, 10],
    "dim7": [0, 3, 6, 9],
    "sus":  [0, 5, 7, 10],
    "aug":  [0, 4, 8, 10],
}

# Shell-2 = the 3 + 7 ("guide tones") that define each chord kind.
_SHELL_INTERVALS: dict[ChordKind, list[int]] = {
    "maj":  [4, 11],
    "min":  [3, 10],
    "dom":  [4, 10],
    "m7b5": [3, 10],
    "dim7": [3, 9],   # b3 + bb7
    "sus":  [5, 10],  # 4 + b7
    "aug":  [4, 10],
}


# ---------------------------------------------------------------------------
# Voicing functions
# ---------------------------------------------------------------------------

def shell_2(chord: ParsedChord, target_low: int = 60) -> list[int]:
    """2-note shell: chord 3 + 7 (or kind-appropriate guide tones).

    Sized to sit between MIDI 53 (F3) and 67 (G4) — the natural left-hand
    Powell / Evans range. Slash chords use the slash bass as the lowest
    note; otherwise the root pc is used as the placement anchor.
    """
    pc = _root_pc(chord)
    if pc is None:
        return []
    kind = classify(chord)
    intervals = _shape_for(kind, _SHELL_INTERVALS)

    base_pc = _bass_pc(chord) if chord.bass else pc
    base = 48 + (base_pc if base_pc is not None else pc)
    pitches = sorted({(48 + pc) + i for i in intervals})
    pitches = _transpose_into_window(pitches, target_low)

    # If the slash bass is set, prefer it as the bottom note.
    if chord.bass and base_pc is not None and pitches:
        bass = _transpose_into_window([base], target_low - 12, slack=12)[0]
        # Keep guide tones above the slash bass within the standard range.
        guide = pitches
        return _clamp(sorted({bass} | set(guide)))[:3]
    return _clamp(pitches)


def rootless_a(chord: ParsedChord, target_low: int = 60) -> list[int]:
    """4-note rootless "A" voicing (3-5-7-9 family)."""
    pc = _root_pc(chord)
    if pc is None:
        return []
    intervals = _shape_for(classify(chord), _A_INTERVALS)
    pitches = sorted({(48 + pc) + i for i in intervals})
    pitches = _transpose_into_window(pitches, target_low)
    return _clamp(pitches)


def rootless_b(chord: ParsedChord, target_low: int = 60) -> list[int]:
    """4-note rootless "B" voicing (inversion of A — alternate per bar)."""
    pc = _root_pc(chord)
    if pc is None:
        return []
    intervals = _shape_for(classify(chord), _B_INTERVALS)
    pitches = sorted({(48 + pc) + i for i in intervals})
    pitches = _transpose_into_window(pitches, target_low)
    return _clamp(pitches)


def drop_2(chord: ParsedChord, target_low: int = 60) -> list[int]:
    """Drop-2 voicing: build close root-3-5-7, drop the 2nd-from-top down."""
    pc = _root_pc(chord)
    if pc is None:
        return []
    intervals = _shape_for(classify(chord), _CLOSE_INTERVALS)
    close = sorted({(48 + pc) + i for i in intervals})
    if len(close) < 4:
        return _clamp(_transpose_into_window(close, target_low))
    # Drop the 2nd-from-top down an octave to spread the voicing.
    second_from_top = close[-2]
    dropped = [p for p in close if p != second_from_top] + [second_from_top - 12]
    pitches = sorted(set(dropped))
    pitches = _transpose_into_window(pitches, target_low)
    return _clamp(pitches)


def quartal(chord: ParsedChord, target_low: int = 60) -> list[int]:
    """McCoy Tyner stacked-fourths.

    Most chords: root + perfect-4th + perfect-4th (so root, 4, b7).
    Dominants: 3-6-9 (the "So What" shape transposed up a 3rd) — gives the
    classic 13(b9) hue without naming a root.
    """
    pc = _root_pc(chord)
    if pc is None:
        return []
    kind = classify(chord)
    if kind == "dom":
        # 3-13-9 stacked: root+4, +4, +4? Use 3, 6 (=13), 9 directly.
        intervals = [4, 9, 14]   # 3 13 9
    elif kind == "m7b5":
        intervals = [3, 8, 13]   # b3 b6 b9 — sounds locrian
    elif kind == "dim7":
        intervals = [3, 9, 14]   # b3 bb7 9
    elif kind == "sus":
        intervals = [5, 10, 15]  # 4 b7 b10 (b3) — McCoy-flavored sus
    elif kind == "aug":
        intervals = [4, 8, 13]   # 3 #5 b9
    elif kind == "min":
        intervals = [0, 5, 10]   # root, 4, b7 (textbook McCoy minor)
    else:  # maj
        intervals = [0, 5, 11]   # root, 4, 7  (gives a IVmaj7-ish color)
    pitches = sorted({(48 + pc) + i for i in intervals})
    pitches = _transpose_into_window(pitches, target_low)
    return _clamp(pitches)


def powell(chord: ParsedChord, target_low: int = 60) -> list[int]:
    """Bud Powell LH: root in octaves + 2-note shell (3 + 7) on top.

    Returns 4 pitches: bass-root, bass-root+12, 3rd, 7th. Slash chords use
    the slash bass for both root pitches so the inversion sounds correct.
    """
    pc = _root_pc(chord)
    if pc is None:
        return []
    kind = classify(chord)
    shell = _shape_for(kind, _SHELL_INTERVALS)

    base_pc = _bass_pc(chord) if chord.bass else pc
    if base_pc is None:
        base_pc = pc
    # Bass octave pair around C2 (MIDI 36) by default, then re-window.
    bass_lo = 36 + base_pc
    pitches = [bass_lo, bass_lo + 12]
    # Guide-tone shell one octave above the upper root.
    shell_root_pc = pc if not chord.bass else pc
    shell_base = bass_lo + 12 + (shell_root_pc - base_pc)
    pitches.extend(shell_base + i for i in shell)

    pitches = sorted(set(pitches))
    # Powell's LH doesn't move with target_low much — keep the bass anchor low,
    # but if target_low is high (>= 60) slide the whole voicing up an octave.
    if target_low >= 60 and pitches and pitches[0] < target_low - 18:
        pitches = [p + 12 for p in pitches]
    return _clamp(pitches)


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------

VOICING_STYLES: list[str] = [
    "rootless_a",
    "rootless_b",
    "drop_2",
    "quartal",
    "shell_2",
    "powell",
]

_DISPATCH: dict[str, Callable[[ParsedChord, int], list[int]]] = {
    "rootless_a": rootless_a,
    "rootless_b": rootless_b,
    "drop_2":     drop_2,
    "quartal":    quartal,
    "shell_2":    shell_2,
    "powell":     powell,
}


def get_voicing(style_name: str) -> Callable[[ParsedChord, int], list[int]]:
    """Return the voicing function for ``style_name``.

    Unknown names fall back to ``rootless_a`` so live-update endpoints can be
    permissive without crashing the master clock.
    """
    key = (style_name or "rootless_a").strip().lower()
    return _DISPATCH.get(key, rootless_a)
