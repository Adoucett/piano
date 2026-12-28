"""Shared types + voicing/rhythm helpers used by every ``style_*.py`` module.

Each style module exposes a single function::

    events_for_bar(
        bar_idx: int,
        chord: ParsedChord,
        beats_per_bar: int,
        bpm: int = 120,
        next_chord: ParsedChord | None = None,
    ) -> list[StyleEvent]

with ``t_offset_ms`` measured from the start of the bar at the supplied
``bpm``. The master clock will normally pass its real ``bpm`` so events line
up with the wall clock; the smoke test omits it and gets 120-bpm-relative
offsets, which is fine for "did the right notes come out?" verification.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from ..analysis import scales as scales_mod
from ..analysis.changes import ParsedChord


# ---------------------------------------------------------------------------
# Event dataclass
# ---------------------------------------------------------------------------

ChannelKind = Literal["piano", "bass", "drums"]


@dataclass(frozen=True)
class StyleEvent:
    """A single timed note inside one bar of a style pattern.

    - ``t_offset_ms`` is measured from the start of the bar.
    - ``channel_kind`` selects the destination (Nord / FluidSynth).
    - ``pitch``/``velocity`` are GM-style 0-127.
    - ``duration_ms`` is how long the note rings before note_off.
    """
    t_offset_ms: int
    channel_kind: ChannelKind
    pitch: int
    velocity: int
    duration_ms: int
    uid: int = field(default=0, kw_only=True, compare=False)     # given by the clock, to tell planned from played


# ---------------------------------------------------------------------------
# GM drum map (subset we use)
# ---------------------------------------------------------------------------

DRUM_KICK = 36
DRUM_SNARE = 38
DRUM_SIDE_STICK = 37
DRUM_HIHAT_CLOSED = 42
DRUM_HIHAT_OPEN = 46
DRUM_RIDE = 51
DRUM_RIDE_BELL = 53
DRUM_LOW_TOM = 45
DRUM_LOW_CONGA = 64
DRUM_HIGH_CONGA = 63
DRUM_CLAVES = 75
DRUM_WOODBLOCK_HI = 76
DRUM_WOODBLOCK_LO = 77
DRUM_CABASA = 69
DRUM_BRUSH_TAP = 39          # Hand clap-ish, used as soft brush hit
DRUM_BRUSH_SWIRL = 40        # Electric snare; some kits map this to brush


# ---------------------------------------------------------------------------
# Time helpers
# ---------------------------------------------------------------------------

def ms_per_beat(bpm: int) -> float:
    return 60_000.0 / max(20, int(bpm))


def bar_ms(bpm: int, beats_per_bar: int) -> int:
    return int(round(ms_per_beat(bpm) * max(1, int(beats_per_bar))))


def beat_to_ms(beat: float, bpm: int) -> int:
    """Convert a beat offset (0.0 = downbeat) to integer ms at ``bpm``."""
    return int(round(float(beat) * ms_per_beat(bpm)))


def swing_eighth_ms(beat: float, bpm: int, swing_ratio: float = 0.66) -> int:
    """Convert a "swing eighth" position to ms.

    Integer beat positions are unaffected; the "and" of each beat is delayed
    by ``swing_ratio`` of the beat (2/3 ≈ classic swing).
    """
    whole = int(beat)
    frac = float(beat) - whole
    if abs(frac - 0.5) < 1e-3:
        frac = swing_ratio
    return int(round((whole + frac) * ms_per_beat(bpm)))


# ---------------------------------------------------------------------------
# Chord-quality classification
# ---------------------------------------------------------------------------

ChordKind = Literal["maj", "min", "dom", "m7b5", "dim7", "sus", "aug"]


def classify(chord: ParsedChord) -> ChordKind:
    """Coarse chord-kind classifier - controls voicing + bass-tone selection."""
    q = (chord.quality or "").lower()
    if "m7b5" in q or "ø" in q:
        return "m7b5"
    if "dim7" in q or q == "dim" or "°" in q:
        return "dim7"
    if "+" in q or "aug" in q:
        return "aug"
    if "sus" in q:
        return "sus"
    if q.startswith("maj") or q == "" or q == "6" or "6/9" in q or "add" in q:
        # Plain triads + 6 + add9 + maj* all behave like a "major" upper structure
        if q.startswith("maj"):
            return "maj"
        if q in ("", "6") or "add" in q or "6/9" in q:
            return "maj"
    if q.startswith("m") and "maj" not in q:
        return "min"
    if q.startswith("7") or q == "7" or q in ("9", "11", "13") or (
        q[:1].isdigit() and "maj" not in q and not q.startswith("m")
    ):
        return "dom"
    if "maj" in q:
        return "maj"
    return "maj"


# ---------------------------------------------------------------------------
# Rootless 4-note jazz voicings (centered around middle C, MIDI 60)
# ---------------------------------------------------------------------------

# Semitones above the chord root for the 4 voiced notes.
# Designed to sit in the C4-G5 range when transposed - the comping register.
_ROOTLESS_INTERVALS: dict[ChordKind, list[int]] = {
    # maj7: 3-5-7-9   (C: E G B D)
    "maj":   [4, 7, 11, 14],
    # m7:   b3-5-b7-9 (Cm7: Eb G Bb D)
    "min":   [3, 7, 10, 14],
    # dom7: 3-13-b7-9 ("A voicing" - C7: E A Bb D)
    "dom":   [4, 9, 10, 14],
    # m7b5: b3-b5-b7-9 (Cm7b5: Eb Gb Bb D)
    "m7b5":  [3, 6, 10, 14],
    # dim7: b3-b5-bb7-9 (Cdim7: Eb Gb A D)
    "dim7":  [3, 6, 9, 14],
    # 7sus: 4-5-b7-9 (C7sus: F G Bb D)
    "sus":   [5, 7, 10, 14],
    # aug7: 3-#5-b7-9 (C+7: E G# Bb D)
    "aug":   [4, 8, 10, 14],
}


def rootless_voicing(chord: ParsedChord, target_low: int = 60) -> list[int]:
    """Return 4 MIDI pitches for a rootless comping voicing.

    The voicing is transposed so its lowest note sits between MIDI 53 (F3)
    and 67 (G4) - the classic "left hand voicing" register where the right
    hand has room to solo above and the bass occupies the octave below.

    ``target_low`` is the desired bottom-pitch (default middle C).

    .. note:: This is the legacy single-voicing helper; new code should
       go through :mod:`backend.engine.voicings` and the per-bar
       ``voicing_style`` parameter on every style module.
    """
    root_pc = scales_mod.root_to_pc(chord.root)
    if root_pc is None:
        return []

    intervals = _ROOTLESS_INTERVALS[classify(chord)]
    base = 48 + root_pc        # bottom of an octave starting from C3 + root pc
    pitches = sorted(set(base + i for i in intervals))
    if not pitches:
        return []

    # Transpose octave-wise so the lowest pitch sits near ``target_low``.
    while pitches[0] < target_low - 6:
        pitches = [p + 12 for p in pitches]
    while pitches[0] > target_low + 7:
        pitches = [p - 12 for p in pitches]

    # Clamp to a sensible range so a high chord doesn't escape the keyboard.
    pitches = [max(36, min(96, p)) for p in pitches]
    return sorted(set(pitches))


def voicing_for_bar(
    chord: ParsedChord,
    bar_idx: int,
    voicing_style: str = "rootless_a",
    target_low: int = 60,
) -> list[int]:
    """Pick a voicing for ``chord`` honoring per-bar A/B alternation.

    When ``voicing_style == 'rootless_a'``, even bars use the A voicing and
    odd bars use the B voicing — this is the bebop-comping convention that
    keeps consecutive ii-V-I voice-leadings smooth. All other styles are
    used verbatim on every bar.
    """
    # Local import to avoid an import cycle: voicings.py imports classify
    # from this module.
    from .voicings import get_voicing
    name = (voicing_style or "rootless_a").strip().lower()
    if name == "rootless_a":
        name = "rootless_a" if (bar_idx % 2 == 0) else "rootless_b"
    return get_voicing(name)(chord, target_low)


# ---------------------------------------------------------------------------
# Walking-bass helpers
# ---------------------------------------------------------------------------

# Chord-tone semitone offsets used for "good" bass targets per chord-kind.
_CHORD_TONES: dict[ChordKind, list[int]] = {
    "maj":  [0, 4, 7, 11],
    "min":  [0, 3, 7, 10],
    "dom":  [0, 4, 7, 10],
    "m7b5": [0, 3, 6, 10],
    "dim7": [0, 3, 6, 9],
    "sus":  [0, 5, 7, 10],
    "aug":  [0, 4, 8, 10],
}


def chord_tones_midi(chord: ParsedChord, octave_base: int = 36) -> list[int]:
    """Return chord tones as MIDI pitches in the given octave.

    ``octave_base`` 36 = C2 (the bass register). Includes only the 1-3-5-7
    tones; useful as a small "pool" for walking lines.
    """
    pc = scales_mod.root_to_pc(chord.root)
    if pc is None:
        return []
    base = octave_base + pc
    return [base + s for s in _CHORD_TONES[classify(chord)]]


def bass_root_midi(chord: ParsedChord, octave_base: int = 36) -> int | None:
    """Return the MIDI pitch of the chord's bass root in the given octave.

    Honors slash-chord bass: ``Db/Ab`` returns the Ab pitch.
    """
    bass_letter = chord.bass or chord.root
    pc = scales_mod.root_to_pc(bass_letter)
    if pc is None:
        return None
    return octave_base + pc


def walking_bass_line(
    chord: ParsedChord,
    next_chord: ParsedChord | None,
    beats_per_bar: int = 4,
    octave_base: int = 36,
) -> list[int]:
    """Build a simple walking-quarter-note bass line for one bar.

    Bebop-flavored rules:
      - Beat 1: chord root
      - Middle beats: chord tones (3rd, 5th, 7th depending on length)
      - Last beat: chromatic approach to the *next* chord's root (semitone
        above or below). If ``next_chord`` is None we use the 5th instead.

    Returns a list of length ``beats_per_bar``.
    """
    root = bass_root_midi(chord, octave_base)
    if root is None:
        return []

    pool = chord_tones_midi(chord, octave_base) or [root]

    # Approach tone: closest semitone neighbor to next root
    if next_chord is not None:
        next_root = bass_root_midi(next_chord, octave_base)
    else:
        next_root = None
    if next_root is None:
        # Default: 5th of the current chord (good "stay" approach)
        approach = pool[2] if len(pool) > 2 else pool[-1]
    else:
        # half-step below next root keeps lines feeling forward-motion;
        # half-step above is fine too. Pick whichever stays in register.
        below = next_root - 1
        above = next_root + 1
        approach = below if below >= octave_base else above

    line: list[int] = []
    for i in range(beats_per_bar):
        if i == 0:
            line.append(root)
        elif i == beats_per_bar - 1:
            line.append(approach)
        else:
            # cycle through chord tones (skipping root which we already played)
            non_root = [t for t in pool if t != root]
            if not non_root:
                line.append(root)
            else:
                line.append(non_root[(i - 1) % len(non_root)])

    return line
