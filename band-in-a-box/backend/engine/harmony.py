"""What a bass player needs to know about a chord: its bass note, fifth, chord
tones and scale, as pitch classes.

Reads more spellings than ``analysis.changes`` (``C-7``, ``C^7``, ``Ch7``,
``C13b9``, ``Calt`` ...), so altered and extended chords get the right notes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from ..analysis import scales as scales_mod
from ..analysis.changes import ParsedChord


@dataclass(frozen=True)
class Harmony:
    bass: int                    # slash bass, or the root
    root: int
    fifth: int
    tones: frozenset[int]
    scale: frozenset[int]
    dominant: bool = False
    slash: bool = False


def plain_symbol(text: str) -> str:
    """Rewrite shorthand spellings of a chord symbol into the common ones."""
    m = re.match(r"([A-Ga-g][b#♭♯]?)(.*)$", text.strip())
    if not m:
        return text
    root, rest = m.groups()
    rest = re.sub(r"6/9", "69", rest)
    rest = re.sub(r"^-", "m", rest).replace("^", "maj")
    rest = re.sub(r"^h7?", "m7b5", rest)
    rest = re.sub(r"^(?:min|mi)(?!n)", "m", rest)
    rest = re.sub(r"^(?:Ma|ma|MA)(?!j)", "maj", rest)
    return root + rest


@lru_cache(maxsize=512)
def _intervals(quality: str) -> tuple[int, frozenset[int], frozenset[int], bool]:
    """(fifth, chord tones, scale, is it a dominant) in semitones above the root."""
    q = plain_symbol("C" + quality)[1:].lower().replace("(", "").replace(")", "")
    minor = q.startswith("m") and not q.startswith("maj")
    flat5 = "b5" in q
    sharp5 = any(x in q for x in ("#5", "+", "aug", "alt"))
    if "dim" in q:
        return 6, frozenset({0, 3, 6, 9} if "7" in q else {0, 3, 6}), frozenset({0, 2, 3, 5, 6, 8, 9, 11}), False
    if minor and flat5:
        return 6, frozenset({0, 3, 6, 10}), frozenset({0, 2, 3, 5, 6, 8, 10}), False
    if minor:
        top = 11 if "maj" in q else 9 if q.startswith("m6") else 10
        fifth = 8 if sharp5 else 7
        scale = {0, 2, 3, 5, 7, 9, 11} if top == 11 else {0, 2, 3, 5, 7, 9, 10}
        return fifth, frozenset({0, 3, fifth, top}), frozenset(scale), False
    seventh = bool(re.match(r"(7|9|11|13|alt|\+7|\+9|aug7)", q)) or bool(re.search(r"(7|9|13)", q) and "sus" in q)
    if "sus" in q:
        scale = {0, 1, 4, 5, 7, 8, 10} if "b9" in q else {0, 2, 4, 5, 7, 9, 10}
        return 7, frozenset({0, 5, 7, 10} if seventh else {0, 5, 7}), frozenset(scale), seventh
    fifth = 8 if sharp5 else 6 if flat5 else 7
    if seventh:
        if "alt" in q or "#9" in q or ("b9" in q and (sharp5 or flat5)):
            scale = {0, 1, 3, 4, 6, 8, 10}
        elif sharp5:
            scale = {0, 2, 4, 6, 8, 10}
        elif "b9" in q or "b13" in q:
            scale = {0, 1, 4, 5, 7, 8, 10}
        elif "#11" in q or flat5:
            scale = {0, 2, 4, 6, 7, 9, 10}
        else:
            scale = {0, 2, 4, 5, 7, 9, 10}
        return fifth, frozenset({0, 4, fifth, 10}), frozenset(scale | {fifth}), True
    tones = {0, 4, fifth} | ({11} if "maj" in q else set()) | ({9} if q.startswith("6") else set())
    scale = {0, 2, 4, 6, 8, 9, 11} if sharp5 else {0, 2, 4, 6, 7, 9, 11} if flat5 or "#11" in q else {0, 2, 4, 5, 7, 9, 11}
    return fifth, frozenset(tones), frozenset(scale | {fifth}), False


@lru_cache(maxsize=1024)
def _harmony(root: str, quality: str, bass: str | None) -> Harmony:
    r = scales_mod.root_to_pc(root) or 0
    b = scales_mod.root_to_pc(bass) if bass else r
    b = r if b is None else b
    fifth, tones, scale, dominant = _intervals(quality)
    up = lambda xs: frozenset((r + x) % 12 for x in xs)
    return Harmony(b, r, (r + fifth) % 12, up(tones) | {b}, up(scale) | {b}, dominant, b != r)


def harmony_of(chord: ParsedChord) -> Harmony:
    return _harmony(chord.root, chord.quality, chord.bass)
