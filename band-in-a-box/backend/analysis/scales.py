"""Scale and mode definitions for the practice mode."""
from __future__ import annotations


# Three name conventions - sharp keys use _SHARP_NAMES, flat keys use
# _FLAT_NAMES, "C" uses the mixed default that the rest of the app started with.
_SHARP_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_FLAT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
_MIXED_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

_PITCH_NAMES = _MIXED_NAMES  # backwards-compat for any module reading this

# Accept all common enharmonic spellings of roots. The practice dropdown
# shows them all so jazz players can pick Db, Eb, Gb, Ab, Bb directly
# instead of having to mentally translate to C#, D#, F#, G#, A#.
_ROOT_TO_PC: dict[str, int] = {
    "C": 0, "B#": 0,
    "C#": 1, "Db": 1,
    "D": 2,
    "D#": 3, "Eb": 3,
    "E": 4, "Fb": 4,
    "F": 5, "E#": 5,
    "F#": 6, "Gb": 6,
    "G": 7,
    "G#": 8, "Ab": 8,
    "A": 9,
    "A#": 10, "Bb": 10,
    "B": 11, "Cb": 11,
}

_ROOT_INDEX = _ROOT_TO_PC  # alias for any caller using the old name


def _names_for_root(root: str) -> list[str]:
    """Choose the appropriate 12-note spelling table based on the root's
    accidental. Db/Eb/Gb/Ab/Bb roots use flats throughout; sharp roots use
    sharps; natural roots use the mixed default."""
    if "b" in root:
        return _FLAT_NAMES
    if "#" in root:
        return _SHARP_NAMES
    if root in ("F",):  # F major canonically uses Bb (a flat)
        return _FLAT_NAMES
    return _MIXED_NAMES


# Intervals (semitones from the root) for each scale type.
_SCALE_INTERVALS: dict[str, list[int]] = {
    # Diatonic modes
    "Major (Ionian)":         [0, 2, 4, 5, 7, 9, 11],
    "Natural minor (Aeolian)":[0, 2, 3, 5, 7, 8, 10],
    "Dorian":                 [0, 2, 3, 5, 7, 9, 10],
    "Phrygian":               [0, 1, 3, 5, 7, 8, 10],
    "Lydian":                 [0, 2, 4, 6, 7, 9, 11],
    "Mixolydian":             [0, 2, 4, 5, 7, 9, 10],
    "Locrian":                [0, 1, 3, 5, 6, 8, 10],
    # Minor variants
    "Harmonic minor":         [0, 2, 3, 5, 7, 8, 11],
    "Melodic minor (ascending)": [0, 2, 3, 5, 7, 9, 11],
    # Jazz / world
    "Lydian dominant":        [0, 2, 4, 6, 7, 9, 10],
    "Altered (super-Locrian)":[0, 1, 3, 4, 6, 8, 10],
    "Phrygian dominant":      [0, 1, 4, 5, 7, 8, 10],
    "Whole tone":             [0, 2, 4, 6, 8, 10],
    "Diminished (W-H)":       [0, 2, 3, 5, 6, 8, 9, 11],
    "Diminished (H-W)":       [0, 1, 3, 4, 6, 7, 9, 10],
    # Pentatonic / blues
    "Major pentatonic":       [0, 2, 4, 7, 9],
    "Minor pentatonic":       [0, 3, 5, 7, 10],
    "Blues":                  [0, 3, 5, 6, 7, 10],
    "Chromatic":              [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11],
}


SCALE_TYPES: list[str] = list(_SCALE_INTERVALS.keys())
# Dropdown roots include both sharp and flat spellings for the five
# black-key roots so the user can pick the spelling they read in their charts.
ROOT_NAMES: list[str] = [
    "C", "Db", "C#", "D", "Eb", "D#", "E", "F", "Gb", "F#",
    "G", "Ab", "G#", "A", "Bb", "A#", "B",
]


def root_to_pc(root: str) -> int | None:
    """Map any spelling (Db, C#, etc.) to a pitch class."""
    return _ROOT_TO_PC.get(root)


def scale_pitch_classes(root: str, scale: str) -> set[int]:
    """Return the set of pitch classes (0-11) for `<root> <scale>`."""
    root_idx = root_to_pc(root)
    intervals = _SCALE_INTERVALS.get(scale)
    if root_idx is None or intervals is None:
        return set()
    return {(root_idx + i) % 12 for i in intervals}


def scale_note_names(root: str, scale: str) -> list[str]:
    """Return the in-scale notes starting from the root, spelled with the
    root's preferred accidental convention (Db major -> Db Eb F Gb Ab Bb C)."""
    root_idx = root_to_pc(root)
    intervals = _SCALE_INTERVALS.get(scale)
    if root_idx is None or intervals is None:
        return []
    names_table = _names_for_root(root)
    return [names_table[(root_idx + i) % 12] for i in intervals]


def is_in_scale(pitch: int, root: str, scale: str) -> bool:
    return (pitch % 12) in scale_pitch_classes(root, scale)


def scale_degree_for_pitch(pitch: int, root: str, scale: str) -> str | None:
    """Return the scale-degree label for a pitch ("1", "2", "b3", "#4", ...)
    relative to the given root + scale. None if the pitch isn't in the scale."""
    root_idx = root_to_pc(root)
    intervals = _SCALE_INTERVALS.get(scale)
    if root_idx is None or intervals is None:
        return None
    semis = (int(pitch) - root_idx) % 12
    if semis not in intervals:
        return None
    return _DEGREE_LABELS.get(semis)


def pc_to_name(pc: int, root_for_spelling: str = "C") -> str:
    """Spell a pitch class using the convention implied by the root."""
    return _names_for_root(root_for_spelling)[int(pc) % 12]


# Common scale-degree spellings. Cover all 12 chromatic positions so we can
# label any pitch relative to a root (used for "Add #4" or "b3" displays).
_DEGREE_LABELS: dict[int, str] = {
    0: "1",
    1: "b2",
    2: "2",
    3: "b3",
    4: "3",
    5: "4",
    6: "#4",
    7: "5",
    8: "b6",
    9: "6",
    10: "b7",
    11: "7",
}


# Suggested vamp chord for each scale. Each entry is (chord_suffix,
# semitone_intervals_from_root). When a user picks "Dorian", they typically
# want to solo over an m7 chord built on the modal tonic; "Mixolydian" wants
# a dominant 7, etc. We bias toward the most-common "color tone" voicing.
_VAMP_SUGGESTIONS: dict[str, tuple[str, list[int], str]] = {
    "Major (Ionian)":            ("maj7",      [0, 4, 7, 11],           "Ionian sits over Imaj7. Try guide tones 3-7 (E-B in C)."),
    "Natural minor (Aeolian)":   ("m7",        [0, 3, 7, 10],           "Aeolian over im7. Lean on 1-b3-5 with b7 for resolution."),
    "Dorian":                    ("m7",        [0, 3, 7, 10],           "Dorian (m7 with NATURAL 6) - the 6 is the magic note. Try Am Dorian over Am7."),
    "Phrygian":                  ("m7",        [0, 3, 7, 10],           "Phrygian's b2 gives Spanish/flamenco flavor over m7."),
    "Lydian":                    ("maj7",      [0, 4, 7, 11],           "Lydian over maj7#11 - that #11 is the signature. Hover on it."),
    "Mixolydian":                ("7",         [0, 4, 7, 10],           "Mixolydian over a dominant 7. The b7 plus natural 3 = bluesy."),
    "Locrian":                   ("m7b5",      [0, 3, 6, 10],           "Locrian is the half-diminished sound. The b5 is uncomfortable - that's the point."),
    "Harmonic minor":            ("m(maj7)",   [0, 3, 7, 11],           "Harmonic minor over m(maj7). Or over V7b9 in a minor ii-V-i."),
    "Melodic minor (ascending)": ("m(maj7)",   [0, 3, 7, 11],           "Melodic minor over m(maj7) or m6. Modern jazz staple."),
    "Lydian dominant":           ("9",         [0, 4, 7, 10, 14 % 12],  "Lydian dominant = 7#11. Use over alt-V7 or non-functional dominants."),
    "Altered (super-Locrian)":   ("7",         [0, 4, 7, 10],           "Altered scale over a V7alt chord (b9 #9 #11 b13). Resolves hard."),
    "Phrygian dominant":         ("7",         [0, 4, 7, 10, 13 % 12],  "Phrygian dominant = 7b9. Spanish/Middle-Eastern color."),
    "Whole tone":                ("7",         [0, 4, 8, 10],           "Whole tone over 7#5 or 7b13. Dreamlike, unresolved."),
    "Diminished (W-H)":          ("m7b5",      [0, 3, 6, 10],           "W-H diminished over m7b5 or diminished 7th chords."),
    "Diminished (H-W)":          ("7",         [0, 4, 7, 10, 13 % 12],  "H-W diminished over V7b9. Bird used this all the time."),
    "Major pentatonic":          ("",          [0, 4, 7],               "Major pentatonic over I (or major 6/9). Safest possible melodic choice."),
    "Minor pentatonic":          ("m7",        [0, 3, 7, 10],           "Minor pentatonic over m7 or just plain minor. Goes everywhere."),
    "Blues":                     ("7",         [0, 4, 7, 10],           "Blues scale over a dominant 7 - the b5 is the blue note. Bend into it."),
    "Chromatic":                 ("",          [],                      "Chromatic is the absence of a scale. Use chromatic passing tones, not full lines."),
}


def vamp_chord_for_scale(root: str, scale: str) -> tuple[str, list[str], str]:
    """Return (chord_symbol, voicing_note_names, tip_text) for the most
    common vamp chord under this scale.

    Voicing is rendered in a comfortable middle register (root in octave 3).
    """
    root_idx = root_to_pc(root)
    suffix, intervals, tip = _VAMP_SUGGESTIONS.get(
        scale, ("", [0, 4, 7], "Try arpeggiating slowly while playing the scale.")
    )
    if root_idx is None:
        return "", [], tip

    base_midi = 36 + root_idx       # roots between MIDI 36 (C2) and 47 (B2)
    pitches = sorted({base_midi + i for i in intervals})
    # Add the root one octave up for body
    if pitches:
        pitches.append(pitches[0] + 12)
        pitches = sorted(set(pitches))
    names_table = _names_for_root(root)
    note_names = [_midi_to_name_with_table(p, names_table) for p in pitches]
    chord_symbol = f"{root}{suffix}" if suffix else root
    return chord_symbol, note_names, tip


def build_vamp_packet(root: str, scale: str, bpm: int = 76, bars: int = 4) -> dict:
    """Construct a ChatMIDI packet that loops a soft 4-bar vamp built from the
    scale's suggested chord. Designed to be sent to the scheduler with
    loop=True so the user can improvise over it."""
    symbol, note_names, _tip = vamp_chord_for_scale(root, scale)
    pitches: list[int] = []
    names_table = _names_for_root(root)
    for n in note_names:
        p = _name_to_midi_safe(n)
        if p is not None:
            pitches.append(p)
    if not pitches:
        return {"meta": {"tempo_bpm": bpm}, "raw_events": []}

    ms_per_q = int(60_000 / max(20, bpm))
    raw: list[dict] = []
    chords_out: list[dict] = []
    for bar in range(1, bars + 1):
        t_on = (bar - 1) * 4 * ms_per_q
        t_off = bar * 4 * ms_per_q - 50  # tiny gap between repeats
        for p in pitches:
            raw.append({"t_ms": t_on, "p": p, "on": True, "v": 52})
            raw.append({"t_ms": t_off, "p": p, "on": False, "v": 0})
        chords_out.append({
            "bar": bar,
            "beat": 1.0,
            "symbol": symbol,
            "voicing": note_names,
            "dur_q": 4.0,
            "dyn": "p",
        })

    return {
        "meta": {
            "tempo_bpm": bpm,
            "time_signature": "4/4",
            "key_guess": f"{root} {scale}",
            "duration_bars": bars,
            "captured_freeform": False,
            "source": {"kind": "vamp", "root": root, "scale": scale},
        },
        "chords": chords_out,
        "melody": [],
        "raw_events": sorted(raw, key=lambda d: (d["t_ms"], not d["on"], d["p"])),
    }


def _midi_to_name(pitch: int) -> str:
    """Mixed-default name (backwards-compat)."""
    octave = (pitch // 12) - 1
    return f"{_MIXED_NAMES[pitch % 12]}{octave}"


def _midi_to_name_with_table(pitch: int, names_table: list[str]) -> str:
    octave = (pitch // 12) - 1
    return f"{names_table[pitch % 12]}{octave}"


def _name_to_midi_safe(name: str) -> int | None:
    """Local fallback name->MIDI parser (avoids a circular import)."""
    if not name or len(name) < 2:
        return None
    name = name.replace("\u266d", "b").replace("\u266f", "#")
    letter = name[0].upper()
    base_map = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
    if letter not in base_map:
        return None
    base = base_map[letter]
    i = 1
    while i < len(name) and name[i] in "#b":
        base += 1 if name[i] == "#" else -1
        i += 1
    try:
        octave = int(name[i:])
    except ValueError:
        return None
    return (octave + 1) * 12 + base
