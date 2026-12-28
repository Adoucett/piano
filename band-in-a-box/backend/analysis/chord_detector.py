"""Jazz-grade chord recognizer.

Covers the full Real Book / Bird vocabulary:

    Triads:        major, minor, dim, aug, sus2, sus4, 5 (power chord)
    Sevenths:      maj7, 7, m7, m(maj7), m6, 6, dim7, m7b5 (half-dim), aug7, augmaj7
    Extensions:    add9, 6/9, 9, 11, 13, maj9, maj13, m9, m11, m13
    Suspended:     sus2, sus4, 7sus4, 9sus4, 13sus4
    Alterations:   b5, #5, b9, #9, #11, b13 - any combination
    Slash chords:  any of the above with a non-root bass (e.g. G7/B, Cmaj7/E, Bb/D)

Strategy: for each pitch-class that could be the root, compute the interval
set and classify it via a holistic decision tree (triad type -> 7th type ->
tensions/alterations). Score the match. The non-inversion / root-equals-bass
case gets a small bonus. The highest-scoring interpretation wins, and if the
chosen root is not the bass we emit a slash chord.

For rich voicings (e.g. Charlie Parker rootless: 3-7-9-13 over an implied root)
we additionally try the bass note as a "virtual" root even if it isn't in the
played pitches.
"""
from __future__ import annotations

from dataclasses import dataclass


# Pitch class names. We default to "mixed" (sharp 5/#11 inside chord symbols,
# but stick with conventional letters for roots). Spelling is just a hint -
# the LLM and the human-readable export are unambiguous about pitch.
_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]


def midi_to_name(pitch: int) -> str:
    octave = (pitch // 12) - 1
    return f"{_NAMES[pitch % 12]}{octave}"


@dataclass
class _Classification:
    quality_base: str           # "maj7", "7", "m7", "dim7", "m7b5", "sus4", ...
    tensions: list[str]         # ["9", "13", "b9", "#11", ...] - natural extensions first
    explained: set[int]         # pcs (relative to root) that this classification explains
    score: int                  # higher = better fit


def detect_chord(pitches: list[int]) -> tuple[str | None, str | None]:
    """Identify the chord symbol implied by a set of MIDI pitches.

    Returns (symbol, bass_note_name). Examples:
        [60, 64, 67]            -> ("C",        "C")
        [60, 63, 67, 10]        -> ("Cm7",      "C")
        [55, 59, 62, 65, 69]    -> ("G9",       "G")
        [62, 65, 68, 71, 74]    -> ("Dm9b5"?,   "D")   - half-dim with 9
        [60, 64, 67, 70, 74, 81]-> ("C13",      "C")
        [60, 63, 66, 69]        -> ("Cdim7",    "C")
        [60, 64, 68, 70]        -> ("C7#5",     "C")
        [60, 65, 67, 70]        -> ("C7sus4",   "C")
        [64, 67, 60]            -> ("C/E",      "E")
    """
    if not pitches:
        return None, None

    sorted_p = sorted(pitches)
    bass_pc = sorted_p[0] % 12
    pcs = frozenset(p % 12 for p in pitches)

    if len(pcs) == 1:
        single = next(iter(pcs))
        return _NAMES[single], _NAMES[bass_pc]

    best: tuple[int, str] | None = None  # (score, symbol)

    # Try every present pitch class as a root candidate.
    for root in pcs:
        intervals = frozenset((pc - root) % 12 for pc in pcs)
        cl = _classify(intervals)
        if cl is None:
            continue
        score = cl.score
        # Bonus when root is the bass (no inversion)
        if root == bass_pc:
            score += 8
        else:
            # Small bias toward roots that explain the bass note as a chord
            # tone (R, 3, 5, 7); larger penalty if bass is an unrelated note.
            interval_to_bass = (bass_pc - root) % 12
            if interval_to_bass in (0, 3, 4, 6, 7, 8, 10, 11):
                score += 1
            else:
                score -= 3

        suffix = _format_suffix(cl)
        symbol = _NAMES[root] + suffix
        if root != bass_pc:
            symbol = f"{symbol}/{_NAMES[bass_pc]}"

        if best is None or score > best[0]:
            best = (score, symbol)

    # Rootless fallback: only fires when no rooted interpretation fit well
    # (covers Bird-style LH voicings: 3-7-9-13 over an implied root). The
    # virtual root is one of the standard intervals below the bass.
    if best is None or best[0] < 18:
        for offset in (3, 4, 5, 7, 8, 10):
            virtual_root = (bass_pc - offset) % 12
            if virtual_root in pcs:
                continue
            intervals = frozenset((pc - virtual_root) % 12 for pc in pcs) | {0}
            cl = _classify(intervals)
            if cl is None:
                continue
            score = cl.score - 16  # heavy penalty for going rootless
            suffix = _format_suffix(cl)
            symbol = _NAMES[virtual_root] + suffix + f"/{_NAMES[bass_pc]}"
            if best is None or score > best[0]:
                best = (score, symbol)

    if best is None:
        return None, _NAMES[bass_pc]
    return best[1], _NAMES[bass_pc]


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _classify(intervals: frozenset[int]) -> _Classification | None:
    """Holistically classify a set of intervals (relative to root, root = 0).

    Returns None if the set has no sensible interpretation.
    """
    if 0 not in intervals:
        return None

    has = {i: (i in intervals) for i in range(12)}

    # Convenience flags
    b9, n9 = has[1], has[2]
    b3, M3 = has[3], has[4]
    P4 = has[5]
    b5, P5, s5 = has[6], has[7], has[8]
    pc9 = has[9]              # ambiguous: 6 OR bb7 OR 13
    b7, M7 = has[10], has[11]

    # === STAGE 1: triad ===
    # Pick the most specific triad shape we can.
    if M3 and P5:
        triad = "maj"
    elif b3 and P5:
        triad = "min"
    elif b3 and b5 and not P5:
        triad = "dim"
    elif M3 and s5 and not P5:
        triad = "aug"
    elif (P4 or n9) and P5 and not M3 and not b3:
        # sus chord
        triad = "sus4" if P4 else "sus2"
    elif M3 and not P5 and not b5 and not s5:
        triad = "maj"      # 5 omitted but third present
    elif b3 and not P5 and not b5:
        triad = "min"      # 5 omitted
    elif M3 and b5 and not P5:
        triad = "maj"      # likely 7b5 / lydian-dom; treat as major triad with b5 as #11
    elif P5 and not M3 and not b3 and not P4 and not n9:
        # Pure power chord
        return _Classification("5", [], {0, 7}, 6)
    else:
        return None

    # === STAGE 2: 7th / 6th ===
    # The pc-9 slot is ambiguous: in a dim context it's bb7; in maj/min context with
    # no b7/M7 it's a 6 chord; with a 7 present it becomes the 13th.
    seventh: str | None = None
    if triad == "dim" and pc9 and not b7 and not M7:
        seventh = "dim7"
    elif M7 and triad in ("maj", "min", "aug", "sus4", "sus2"):
        seventh = "maj7"
    elif b7:
        seventh = "7"
    elif pc9 and triad in ("maj", "min"):
        seventh = "6"

    # Half-diminished special-case: b3 + b5 + b7 (no P5, no M7)
    half_dim = (triad == "dim" and b7 and not M7 and not pc9)
    if half_dim:
        # We'll render this as m7b5; everything else cascades from here.
        return _classify_half_dim(intervals, has)

    # === STAGE 3: tensions / alterations ===
    tensions: list[str] = []

    # 9 family
    if n9 and triad not in ("sus2",):
        tensions.append("9")
    if b9 and seventh in ("7", "maj7", "dim7"):
        tensions.append("b9")
    # #9 = b3 alongside M3 over a dom7
    if b3 and triad == "maj" and seventh == "7":
        tensions.append("#9")

    # 11 family
    if P4 and triad == "min":
        if seventh in ("7", "maj7"):
            tensions.append("11")
        else:
            tensions.append("11")  # m(add11)
    # P4 over a major triad with a dominant or major 7th is the "implied 11"
    # of a 13 chord. Render it implicitly (don't add to tensions) but mark it
    # as explained so it doesn't penalize the score.
    if P4 and triad == "maj" and seventh in ("7", "maj7"):
        pass  # handled by the post-loop `explained.add(5)` below
    # #11 over major:
    if b5 and triad == "maj" and P5:
        tensions.append("#11")
    # #11 written as b5 when no P5 present is handled at format time
    if b5 and triad == "maj" and not P5 and seventh in ("7", "maj7"):
        tensions.append("b5")
    # #11 over min:
    if b5 and triad == "min" and P5 and seventh in ("7", "maj7"):
        tensions.append("#11")

    # 13 family
    if pc9 and seventh in ("7", "maj7") and not has[8]:
        tensions.append("13")
    # b13 over dom7
    if s5 and seventh == "7" and triad == "maj" and P5:
        tensions.append("b13")
    # #5 over dom7 without P5 -> 7#5
    if s5 and seventh == "7" and triad == "maj" and not P5:
        tensions.append("#5")

    # === STAGE 4: quality base ===
    if seventh == "dim7":
        quality_base = "dim7"
    elif triad == "dim" and seventh is None:
        quality_base = "dim"
    elif triad == "aug":
        if seventh == "maj7":
            quality_base = "augmaj7"
        elif seventh == "7":
            quality_base = "aug7"
        else:
            quality_base = "aug"
    elif triad == "sus4":
        if seventh == "7":
            quality_base = "7sus4"
        elif seventh == "maj7":
            quality_base = "maj7sus4"
        else:
            quality_base = "sus4"
    elif triad == "sus2":
        if seventh == "7":
            quality_base = "7sus2"
        elif seventh == "maj7":
            quality_base = "maj7sus2"
        else:
            quality_base = "sus2"
    elif triad == "maj":
        if seventh == "maj7":
            quality_base = "maj7"
        elif seventh == "7":
            quality_base = "7"
        elif seventh == "6":
            quality_base = "6"
        else:
            quality_base = ""  # plain major
    elif triad == "min":
        if seventh == "maj7":
            quality_base = "m(maj7)"
        elif seventh == "7":
            quality_base = "m7"
        elif seventh == "6":
            quality_base = "m6"
        else:
            quality_base = "m"
    else:
        quality_base = ""

    # === STAGE 5: scoring ===
    explained: set[int] = {0}
    # Implied 11 in 13 chords (P4 over maj triad with dom7 or maj7)
    if P4 and triad == "maj" and seventh in ("7", "maj7"):
        explained.add(5)
    if triad == "maj": explained.add(4); explained.add(7)
    elif triad == "min": explained.add(3); explained.add(7)
    elif triad == "dim": explained.add(3); explained.add(6)
    elif triad == "aug": explained.add(4); explained.add(8)
    elif triad == "sus4": explained.add(5); explained.add(7)
    elif triad == "sus2": explained.add(2); explained.add(7)
    if seventh == "maj7": explained.add(11)
    elif seventh == "7": explained.add(10)
    elif seventh == "6": explained.add(9)
    elif seventh == "dim7": explained.add(9)
    for t in tensions:
        if t == "9": explained.add(2)
        elif t == "b9": explained.add(1)
        elif t == "#9": explained.add(3)
        elif t == "11": explained.add(5)
        elif t == "#11": explained.add(6)
        elif t == "b5": explained.add(6)
        elif t == "13": explained.add(9)
        elif t == "b13": explained.add(8)
        elif t == "#5": explained.add(8)

    # Score: count actual chord-tone hits (triad + 7th) and the *named* tensions
    # only. Avoid double-counting (e.g. a b3 is the triad's minor third, not
    # also a "#9" tension).
    triad_pcs = set()
    if triad == "maj": triad_pcs = {0, 4, 7}
    elif triad == "min": triad_pcs = {0, 3, 7}
    elif triad == "dim": triad_pcs = {0, 3, 6}
    elif triad == "aug": triad_pcs = {0, 4, 8}
    elif triad == "sus4": triad_pcs = {0, 5, 7}
    elif triad == "sus2": triad_pcs = {0, 2, 7}
    seventh_pcs: set[int] = set()
    if seventh == "maj7": seventh_pcs = {11}
    elif seventh == "7": seventh_pcs = {10}
    elif seventh == "6" or seventh == "dim7": seventh_pcs = {9}
    tension_pcs_explicit: set[int] = set()
    for t in tensions:
        if t == "9": tension_pcs_explicit.add(2)
        elif t == "b9": tension_pcs_explicit.add(1)
        elif t == "#9": tension_pcs_explicit.add(3)
        elif t == "11": tension_pcs_explicit.add(5)
        elif t == "#11" or t == "b5": tension_pcs_explicit.add(6)
        elif t == "13": tension_pcs_explicit.add(9)
        elif t == "b13" or t == "#5": tension_pcs_explicit.add(8)

    triad_hits = len(triad_pcs & intervals)
    seventh_hits = len(seventh_pcs & intervals)
    tension_hits = len(tension_pcs_explicit & intervals)

    score = 0
    score += 8 * triad_hits
    score += 8 * seventh_hits
    score += 4 * tension_hits
    score -= 6 * len(intervals - explained)
    # If the triad is incomplete (no fifth where you'd expect one), small penalty
    if triad == "maj" and not has[7] and not has[6] and not has[8]:
        score -= 2
    if triad == "min" and not has[7] and not has[6]:
        score -= 2

    return _Classification(
        quality_base=quality_base,
        tensions=tensions,
        explained=explained,
        score=score,
    )


def _classify_half_dim(intervals: frozenset[int], has: dict[int, bool]) -> _Classification:
    """Half-diminished (m7b5) - b3, b5, b7 (no P5, no M7).

    Can carry tensions: 9 (natural), 11, b13 (rare).
    """
    tensions: list[str] = []
    if has[2]: tensions.append("9")
    if has[1]: tensions.append("b9")
    if has[5]: tensions.append("11")
    if has[8]: tensions.append("b13")

    explained = {0, 3, 6, 10}
    for t in tensions:
        if t == "9": explained.add(2)
        elif t == "b9": explained.add(1)
        elif t == "11": explained.add(5)
        elif t == "b13": explained.add(8)

    score = 32 + 4 * len(tensions) - 6 * len(intervals - explained)
    return _Classification(
        quality_base="m7b5",
        tensions=tensions,
        explained=explained,
        score=score,
    )


def _format_suffix(cl: _Classification) -> str:
    """Render the suffix (everything after the root letter) for a classification."""
    qb = cl.quality_base
    tensions = list(cl.tensions)

    has9 = "9" in tensions
    has11 = "11" in tensions
    has13 = "13" in tensions
    natural_extensions = {"9", "11", "13"}
    alts = [t for t in tensions if t not in natural_extensions]

    # Maj7 family
    if qb == "maj7":
        if has13 and has9:
            base = "maj13"
            tensions = [t for t in tensions if t not in ("9", "13")]
        elif has13:
            base = "maj7"
            tensions = [t for t in tensions if t != "13"]
            tensions.append("add13")
        elif has11 and has9:
            base = "maj9add11"
            tensions = [t for t in tensions if t not in ("9", "11")]
        elif has11:
            base = "maj7add11"
            tensions = [t for t in tensions if t != "11"]
        elif has9:
            base = "maj9"
            tensions = [t for t in tensions if t != "9"]
        else:
            base = "maj7"
        return base + _alts_suffix([t for t in tensions if t not in natural_extensions])

    # Dom7 family
    if qb == "7":
        if has13 and has9:
            base = "13"
            tensions = [t for t in tensions if t not in ("9", "11", "13")]
        elif has11 and has9:
            base = "11"
            tensions = [t for t in tensions if t not in ("9", "11")]
        elif has9:
            base = "9"
            tensions = [t for t in tensions if t != "9"]
        elif has13:
            base = "13"
            tensions = [t for t in tensions if t != "13"]
        elif has11:
            base = "11"
            tensions = [t for t in tensions if t != "11"]
        else:
            base = "7"
        return base + _alts_suffix([t for t in tensions if t not in natural_extensions])

    # m7 family
    if qb == "m7":
        if has13 and has9 and has11:
            base = "m13"
            tensions = [t for t in tensions if t not in ("9", "11", "13")]
        elif has11 and has9:
            base = "m11"
            tensions = [t for t in tensions if t not in ("9", "11")]
        elif has9:
            base = "m9"
            tensions = [t for t in tensions if t != "9"]
        else:
            base = "m7"
        return base + _alts_suffix([t for t in tensions if t not in natural_extensions])

    # m(maj7)
    if qb == "m(maj7)":
        if has9:
            base = "m9(maj7)"
            tensions = [t for t in tensions if t != "9"]
        else:
            base = "m(maj7)"
        return base + _alts_suffix([t for t in tensions if t not in natural_extensions])

    # 6 chord
    if qb == "6":
        if has9:
            base = "6/9"
            tensions = [t for t in tensions if t != "9"]
        else:
            base = "6"
        return base + _alts_suffix([t for t in tensions if t not in natural_extensions])
    if qb == "m6":
        if has9:
            base = "m6/9"
            tensions = [t for t in tensions if t != "9"]
        else:
            base = "m6"
        return base + _alts_suffix([t for t in tensions if t not in natural_extensions])

    # Sus chord families
    if qb == "7sus4":
        if has13: base = "13sus4"
        elif has9: base = "9sus4"
        else: base = "7sus4"
        tensions = [t for t in tensions if t not in ("9", "13")]
        return base + _alts_suffix([t for t in tensions if t not in natural_extensions])

    # Dim7, m7b5, aug7, augmaj7, dim, aug, sus2/sus4, plain major/minor
    if qb in ("dim7", "m7b5", "aug7", "augmaj7", "dim", "aug", "sus2", "sus4", ""):
        # Plain triads + tensions => "add9" style
        if qb in ("", "m") and tensions and not any(t in tensions for t in ("11", "13")):
            # Major or minor triad with only "9" extension
            if has9 and len(tensions) == 1:
                return qb + "add9"
        # Otherwise just append tensions
        return qb + _alts_suffix(tensions)
    if qb == "m":
        if has9 and not has11 and not has13:
            return "madd9" + _alts_suffix([t for t in tensions if t != "9"])
        return "m" + _alts_suffix(tensions)
    if qb == "5":
        return "5"

    return qb + _alts_suffix(tensions)


def _alts_suffix(alts: list[str]) -> str:
    """Format a list of alterations/extensions as a chord-symbol suffix."""
    if not alts:
        return ""
    # Sort: extensions first (9/11/13), then alterations
    order = {"9": 0, "11": 1, "13": 2, "b9": 3, "#9": 4, "b5": 5, "#5": 6, "#11": 7, "b13": 8, "add13": 9, "add9": 10, "add11": 11}
    alts = sorted(alts, key=lambda t: order.get(t, 99))
    # Single alteration: render inline (e.g. "7b9", "7#9")
    if len(alts) == 1:
        return alts[0]
    return "(" + ",".join(alts) + ")"
