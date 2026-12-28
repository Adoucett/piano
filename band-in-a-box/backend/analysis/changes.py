"""Jazz chord-changes engine.

Parses chord symbols ("Dbmaj7", "F7(b9)", "Ebm6/Bb"), recommends a scale for
soloing over each chord, builds piano voicings, and assembles a ChatMIDI
packet that loops a backing track of any progression.

The "Joey Alexander vibes" workflow:
1. User types a progression like:    Dbmaj7 | F7(b9) | Ebm6/Bb | Bbm7 | Db/Ab | Gbmaj7
2. App parses each, suggests scales, builds a loop, and switches the
   keyboard's scale highlight on every chord change as it plays back.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from . import scales


# Regex captures: root, quality, optional bass.
# Examples it must handle:
#   "C", "Cm", "Cmaj7", "C7b9", "F#m7b5", "Gbmaj9",
#   "Db/F", "Ebm6/Bb", "D7(b9)", "C13#11"
_CHORD_RE = re.compile(
    r"""^\s*
        ([A-Ga-g][b#]?)                         # root
        \s*
        ([^/]*?)                                # quality (anything not a slash)
        \s*
        (?:/\s*([A-Ga-g][b#]?))?                # optional /bass
        \s*$""",
    re.VERBOSE,
)


@dataclass(frozen=True)
class ParsedChord:
    raw: str                 # original symbol the user typed
    root: str                # canonical spelling ("Db", "F#", ...)
    quality: str             # normalized quality ("maj7", "7b9", "m7b5", ...)
    bass: str | None         # slash-chord bass note ("Ab"), or None

    @property
    def display(self) -> str:
        s = self.root + self.quality
        if self.bass:
            s += "/" + self.bass
        return s


@lru_cache(maxsize=4096)
def parse_chord_symbol(text: str) -> ParsedChord | None:
    """Parse a chord symbol string into ParsedChord. Returns None if unparseable.

    Tolerant of variations: "Dbmaj7" == "DbM7" == "DbMa7"; "F7(b9)" == "F7b9".
    """
    if text is None:
        return None
    raw = str(text).strip().replace("\u266d", "b").replace("\u266f", "#")
    if not raw:
        return None

    m = _CHORD_RE.match(raw)
    if not m:
        return None
    root_raw, quality_raw, bass_raw = m.group(1), (m.group(2) or "").strip(), m.group(3)

    # Canonicalize root capitalization: first letter upper, accidental lower-then-upper.
    root = root_raw[0].upper() + root_raw[1:]
    if root not in scales._ROOT_TO_PC:
        return None
    bass = None
    if bass_raw:
        bass = bass_raw[0].upper() + bass_raw[1:]
        if bass not in scales._ROOT_TO_PC:
            bass = None

    quality = _normalize_quality(quality_raw)
    return ParsedChord(raw=raw, root=root, quality=quality, bass=bass)


def parse_progression(text: str) -> list[ParsedChord]:
    """Split a free-form progression string and parse each chord.

    Separators: `|`, comma, semicolon, or whitespace. Empty / unparseable
    tokens are skipped silently.
    """
    if not text:
        return []
    tokens = re.split(r"[|,;\s]+", text.strip())
    out: list[ParsedChord] = []
    for t in tokens:
        if not t:
            continue
        c = parse_chord_symbol(t)
        if c is not None:
            out.append(c)
    return out


# ---------------------------------------------------------------------------
# Quality normalization - map every common Real Book spelling to a canonical
# form so the scale recommender doesn't have to know about every variant.
# ---------------------------------------------------------------------------

def _normalize_quality(q: str) -> str:
    if not q:
        return ""
    s = q.replace("(", "").replace(")", "").replace(" ", "")
    # Common variants
    s = s.replace("Major7", "maj7").replace("Maj7", "maj7").replace("MA7", "maj7")
    s = s.replace("Major9", "maj9").replace("Maj9", "maj9")
    s = s.replace("Major13", "maj13").replace("Maj13", "maj13")
    s = re.sub(r"M(?![ai])", "maj", s)   # "CM7" -> "Cmaj7", but not "Cm" -> "Cmajm"
    s = s.replace("Δ", "maj")             # delta = major
    s = s.replace("o", "dim").replace("°", "dim")
    s = s.replace("ø", "m7b5").replace("Ø", "m7b5")
    s = s.replace("aug", "+")             # internal canonical form for aug
    s = s.replace("alt", "alt")
    # Keep "maj" lowercase; everything else is fine
    return s


# ---------------------------------------------------------------------------
# Scale recommendation
# ---------------------------------------------------------------------------

def scale_for_chord(chord: ParsedChord) -> tuple[str, str, list[str]]:
    """Return (scale_root, scale_name, alternatives) for soloing over `chord`.

    For slash chords we recommend the upper-chord's scale (the bass is just
    inversion / color), not a new key.
    """
    q = chord.quality.lower()
    root = chord.root

    # --- Diminished / half-diminished ---
    if "m7b5" in q:
        return (root, "Locrian", ["Locrian #2 (mel-min mode VI)"])
    if "dim7" in q or q == "dim":
        return (root, "Diminished (W-H)", [])

    # --- Augmented family ---
    if "+" in q or "aug" in q:
        # +7 / aug7 -> whole tone (or H-W if it's altered)
        if "7" in q:
            return (root, "Whole tone", ["Altered (super-Locrian)"])
        return (root, "Whole tone", [])

    # --- Major family (checked BEFORE minor since "maj7" starts with 'm') ---
    if q.startswith("maj"):
        if "#11" in q or "#5" in q:
            return (root, "Lydian", ["Major (Ionian)"])
        if "b5" in q:
            return (root, "Lydian", ["Major (Ionian)"])
        return (root, "Major (Ionian)", ["Lydian (for the #11 color)"])

    # --- Minor-major (m followed by 'maj' but NOT 'maj' alone) ---
    if q.startswith("m") and not q.startswith("maj") and "maj" in q:
        return (root, "Melodic minor (ascending)", ["Harmonic minor"])

    # --- Plain minor family (m without any 'maj') ---
    if q.startswith("m") and not q.startswith("maj"):
        if "6" in q:
            return (root, "Dorian", ["Melodic minor (ascending)"])
        return (root, "Dorian", ["Aeolian (natural minor)", "Minor pentatonic"])

    # --- Dominant family ---
    # Dominants are: bare "7", a quality starting with "7" (7b9, 7#11, ...),
    # OR a shorthand "9"/"11"/"13" (which means dom7+9, dom7+11, dom7+13).
    # We exclude anything with "add" (Cadd9 is a MAJOR chord, not a dominant),
    # anything with "maj" (Cmaj9 is major), and anything starting with "m" (Cm9).
    is_dominant = (
        (q == "7" or q.startswith("7") or q in ("9", "11", "13"))
        and "add" not in q
        and "maj" not in q
        and "sus2" not in q
        and not q.startswith("m")
    )
    if is_dominant:
        # Altered dominant
        if "alt" in q:
            return (root, "Altered (super-Locrian)", ["Diminished (H-W)"])
        # Specific alterations
        has_b9 = "b9" in q
        has_s9 = "#9" in q
        has_s11 = "#11" in q or "b5" in q
        has_b13 = "b13" in q or "#5" in q
        if has_b9 and has_s11:
            return (root, "Altered (super-Locrian)", ["Diminished (H-W)"])
        if has_b9:
            return (root, "Phrygian dominant", ["Diminished (H-W)"])
        if has_s9:
            return (root, "Altered (super-Locrian)", ["Phrygian dominant"])
        if has_s11:
            return (root, "Lydian dominant", ["Whole tone"])
        if has_b13:
            return (root, "Altered (super-Locrian)", ["Whole tone"])
        return (root, "Mixolydian", ["Blues", "Minor pentatonic (over 7)"])

    # --- Sus chords ---
    if "sus" in q:
        if "7" in q or "9" in q or "13" in q:
            return (root, "Mixolydian", ["Dorian"])
        # sus2 / sus4 without a 7th - ambient, fits major or minor parent
        return (root, "Major (Ionian)", ["Major pentatonic", "Mixolydian"])

    # --- 6 chords (no 7, no maj prefix) ---
    if "6" in q:
        return (root, "Major pentatonic", ["Major (Ionian)"])

    # Plain triad or unknown - default to Ionian
    return (root, "Major (Ionian)", ["Major pentatonic"])


# ---------------------------------------------------------------------------
# Piano voicing builder
# ---------------------------------------------------------------------------

def chord_voicing(chord: ParsedChord) -> list[int]:
    """Build a comfortable mid-register piano voicing for `chord`.

    Conventions:
      - Bass note (slash bass or root) in octave 2 (MIDI 24-35)
      - Upper structure (3, 5, 7, extensions) in octaves 3-4
      - For 9/11/13 chords, include the highest one named
    """
    root_pc = scales.root_to_pc(chord.root)
    if root_pc is None:
        return []

    intervals = _intervals_for_quality(chord.quality)

    base = 36 + root_pc          # MIDI 36..47 - bass region
    upper_base = 48 + root_pc    # MIDI 48..59 - upper structure region

    bass_pc = scales.root_to_pc(chord.bass) if chord.bass else root_pc
    if bass_pc is None:
        bass_pc = root_pc
    bass_midi = 24 + bass_pc
    if bass_midi < 24:
        bass_midi += 12

    voicing: list[int] = [bass_midi]
    # Upper structure - place each interval in the upper octave above bass
    for i in intervals:
        if i == 0 and chord.bass is None:
            continue  # root already in bass
        if i == 0:
            # root over a non-root bass - put it in the upper register
            voicing.append(upper_base)
            continue
        p = upper_base + i
        # Tensions (9, 11, 13) sit even higher
        if i >= 12:
            p = upper_base + i
        voicing.append(p)

    # Deduplicate + sort
    voicing = sorted(set(voicing))
    return voicing


def _intervals_for_quality(quality: str) -> list[int]:
    """Map quality string -> intervals (semitones from root) used in the voicing.

    Aims for reasonable Real-Book voicings, not exhaustive theoretical ones.
    """
    q = quality.lower()

    # Diminished
    if "m7b5" in q:
        return [0, 3, 6, 10]
    if "dim7" in q:
        return [0, 3, 6, 9]
    if q == "dim":
        return [0, 3, 6]

    # Augmented
    if "+" in q or "aug" in q:
        if "maj7" in q:
            return [0, 4, 8, 11]
        if "7" in q:
            return [0, 4, 8, 10]
        return [0, 4, 8]

    # Minor
    if q.startswith("m") and "maj7" in q:
        return [0, 3, 7, 11]
    if q.startswith("m9"):
        return [0, 3, 7, 10, 14]
    if q.startswith("m11"):
        return [0, 3, 7, 10, 14, 17]
    if q.startswith("m13"):
        return [0, 3, 7, 10, 14, 21]
    if q.startswith("m7"):
        return [0, 3, 7, 10]
    if q.startswith("m6"):
        return [0, 3, 7, 9]
    if q == "m" or q.startswith("min"):
        return [0, 3, 7]

    # Dominant
    if q.startswith("7sus") or "sus7" in q:
        return [0, 5, 7, 10]
    if q == "7":
        return [0, 4, 7, 10]
    if q.startswith("7"):
        base = [0, 4, 7, 10]
        if "b9" in q: base.append(13)
        if "#9" in q: base.append(15)
        if "#11" in q or "b5" in q: base.append(18)
        if "13" in q: base.append(21)
        if "b13" in q or "#5" in q: base.append(20)
        return sorted(set(base))
    if q in ("9", "11", "13"):
        base = [0, 4, 7, 10, 14]
        if q == "13":
            base.append(21)
        elif q == "11":
            base.append(17)
        return sorted(set(base))

    # Sus
    if "sus2" in q:
        return [0, 2, 7]
    if "sus4" in q or "sus" in q:
        return [0, 5, 7]

    # Major
    if "maj13" in q:
        return [0, 4, 7, 11, 14, 21]
    if "maj9" in q:
        return [0, 4, 7, 11, 14]
    if "maj7" in q:
        return [0, 4, 7, 11]
    if q == "6":
        return [0, 4, 7, 9]
    if "6/9" in q or "69" in q:
        return [0, 4, 7, 9, 14]
    if "add9" in q:
        return [0, 4, 7, 14]

    # Plain triad
    return [0, 4, 7]


# ---------------------------------------------------------------------------
# Changes loop builder (ChatMIDI packet)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ChordSlice:
    """A chord occupying a span of beats. Used by the practice panel to know
    which chord is active at any given playback time."""

    chord: ParsedChord
    start_ms: int
    end_ms: int
    bar: int
    scale_root: str
    scale_name: str


def build_changes_packet(
    chords: list[ParsedChord],
    bpm: int = 120,
    beats_per_chord: int = 4,
    time_signature: tuple[int, int] = (4, 4),
    loops: int = 1,
) -> tuple[dict, list[ChordSlice]]:
    """Build a ChatMIDI loop that plays each chord for `beats_per_chord` beats.

    Returns (packet, slices). `slices` lists every chord instance in playback
    order with absolute t_ms - the practice panel uses this to swap the
    keyboard's scale highlight on each chord change.
    """
    if not chords:
        return {"meta": {"tempo_bpm": bpm}, "raw_events": []}, []

    ms_per_q = int(60_000 / max(20, bpm))
    raw: list[dict] = []
    chords_out: list[dict] = []
    slices: list[ChordSlice] = []

    total_bars = 0
    t_cursor = 0
    for _loop in range(max(1, loops)):
        for ci, ch in enumerate(chords):
            voicing = chord_voicing(ch)
            if not voicing:
                continue
            t_on = t_cursor
            t_off = t_cursor + beats_per_chord * ms_per_q - 50  # tiny gap
            for p in voicing:
                raw.append({"t_ms": t_on, "p": p, "on": True, "v": 48})
                raw.append({"t_ms": t_off, "p": p, "on": False, "v": 0})

            bar = total_bars + 1
            beats_per_bar = float(time_signature[0])
            beat = (
                ((ci * beats_per_chord) % beats_per_bar) + 1.0
                if beats_per_chord <= beats_per_bar
                else 1.0
            )

            scale_root, scale_name, _alts = scale_for_chord(ch)
            chords_out.append({
                "bar": bar,
                "beat": round(beat, 3),
                "symbol": ch.display,
                "voicing": [scales._midi_to_name_with_table(p, scales._names_for_root(ch.root))
                            for p in voicing],
                "dur_q": float(beats_per_chord),
                "dyn": "p",
            })
            slices.append(ChordSlice(
                chord=ch, start_ms=t_on, end_ms=t_cursor + beats_per_chord * ms_per_q,
                bar=bar, scale_root=scale_root, scale_name=scale_name,
            ))

            t_cursor += beats_per_chord * ms_per_q
            # advance the bar counter if a full bar's worth of beats has elapsed
            total_bars = t_cursor // (int(time_signature[0]) * ms_per_q)

    raw.sort(key=lambda d: (d["t_ms"], not d["on"], d["p"]))
    return {
        "meta": {
            "tempo_bpm": bpm,
            "time_signature": f"{time_signature[0]}/{time_signature[1]}",
            "duration_bars": max(total_bars, 1),
            "captured_freeform": False,
            "source": {
                "kind": "changes_loop",
                "beats_per_chord": beats_per_chord,
            },
        },
        "chords": chords_out,
        "melody": [],
        "raw_events": raw,
    }, slices


# ---------------------------------------------------------------------------
# Scale-map summary for the UI (chord-by-chord recommendations)
# ---------------------------------------------------------------------------

def scale_map(chords: list[ParsedChord]) -> list[dict[str, object]]:
    """Per-chord recommended scale + alternatives. The shape mirrors
    `parse_progression`'s output (rich fields) so frontends can rely on a
    single ScaleMapEntry type whether the source is a standard or a free
    progression text."""
    out: list[dict[str, object]] = []
    for ch in chords:
        scale_root, scale_name, alts = scale_for_chord(ch)
        out.append({
            "chord": ch.display,
            "root": ch.root,
            "quality": ch.quality,
            "bass": ch.bass,
            "scale": f"{scale_root} {scale_name}",
            "scale_root": scale_root,
            "scale_name": scale_name,
            "alternatives": list(alts),
        })
    return out
