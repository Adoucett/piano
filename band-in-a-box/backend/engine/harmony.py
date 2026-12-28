"""What a bass player needs to know about a chord: its bass note, fifth, chord
tones and scale, as pitch classes.

Reads more spellings than ``analysis.changes`` (``C-7``, ``C^7``, ``Ch7``,
``C13b9``, ``Calt`` ...), so altered and extended chords get the right notes.

``tones`` and ``scale`` are for the bass. What the symbol spells out beyond them (its
kind of third and seventh, its tensions) is kept apart, for the chording instruments.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Iterable, NamedTuple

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
    # For the chords only, in semitones above the root. They do not count when two
    # harmonies are compared: C7 to C13 is no new chord to a bass player.
    third: int | None = field(default=None, compare=False)       # 4, 3, 5 sus, 2 sus2, None in a power chord
    seventh: int | None = field(default=None, compare=False)     # 10, 11, 9 (sixth or dim7), 8 (mb6), None in a triad
    tensions: tuple[int, ...] = field(default=(), compare=False)  # written in the symbol: 1 b9, 2, 3 #9, 5, 6 #11, 8 b13, 9


@lru_cache(maxsize=4096)
def plain_symbol(text: str) -> str:
    """Rewrite shorthand spellings of a chord symbol into the common ones."""
    m = re.match(r"([A-Ga-g][b#♭♯]?)(.*)$", text.strip())
    if not m:
        return text
    root, rest = m.groups()
    rest = re.sub(r"^\*(.*)\*$", r"\1", rest)      # iReal puts a quality typed by hand between stars: C*-^*
    rest = re.sub(r"6/9", "69", rest)
    rest = re.sub(r"^-", "m", rest).replace("^", "maj")
    rest = re.sub(r"^mmaj$", "mmaj7", rest)
    rest = re.sub(r"^h7?", "m7b5", rest)
    rest = re.sub(r"^(?:min|mi)(?!n)", "m", rest)
    rest = re.sub(r"^(?:Ma|ma|MA)(?!j|dd)", "maj", rest)
    return root + rest


_TENSIONS = {"b9": 1, "9": 2, "#9": 3, "11": 5, "#11": 6, "b13": 8, "13": 9}
_INSTEAD = {1: {2}, 2: {1}, 3: {2}, 6: {5}, 8: {9}, 9: {8}}      # what a tension takes the place of in the scale
_KNOWN = re.compile(r"5|mb6|(?:maj|mmaj|dimmaj|dim|m|(?:\+|aug)(?:maj)?)?(?:69|6|7|9|11|13)?"
                    r"(?:alt|\+|[b#]5|[b#]9|#11|b13|sus[24]?|add(?:3|9|11|13))*")


class _Reading(NamedTuple):
    """A chord quality, in semitones above the root."""
    fifth: int
    tones: frozenset[int]
    scale: frozenset[int]
    dominant: bool
    third: int | None
    seventh: int | None
    tensions: tuple[int, ...]


def _plain_quality(quality: str) -> str:
    return plain_symbol("C" + quality)[1:].lower().replace("(", "").replace(")", "")


def not_understood(qualities: Iterable[str]) -> list[str]:
    """The chord qualities with something in them that is not read, only guessed around."""
    def known(q: str) -> bool:
        return bool(_KNOWN.fullmatch(q)) and not (q.startswith("m") and not q.startswith("maj") and "sus" in q)
    return sorted({q for q in qualities if not known(_plain_quality(q))})


@lru_cache(maxsize=512)
def _intervals(quality: str) -> _Reading:
    """Read a chord quality."""
    q = _plain_quality(quality)
    minor = q.startswith("m") and not q.startswith("maj")
    major7 = "maj" in q
    flat5 = "b5" in q
    sharp5 = any(x in q for x in ("#5", "+", "aug", "alt"))
    fifth = 8 if sharp5 else 6 if flat5 else 7
    written = {_TENSIONS[x] for x in re.findall(r"[b#]9|#11|b13|9|11|13", q)}
    if "alt" in q and not written & {1, 3}:
        written.add(1)
    own = re.sub(r"add\d+", "", q)                 # an added note brings no seventh with it
    dominant = False

    if "dim" in q:
        third, fifth, seventh = 3, 6, 11 if major7 else 9 if "7" in q else None
        scale = {0, 2, 3, 5, 6, 8, 9, 11}
    elif minor:
        third = 3
        seventh = (11 if major7 else 9 if q.startswith("m6") else 8 if q.startswith("mb6")
                   else 10 if re.match(r"m(7|9|11|13)", own) else None)
        if flat5:
            fifth, scale = 6, {0, 2, 3, 5, 6, 8, 10}
        elif major7:
            scale = {0, 2, 3, 5, 7, 9, 11}
        elif sharp5 or seventh == 8:
            scale = {0, 2, 3, 5, 7, 8, 10}
        else:                                      # a plain triad too: the b7 is a passing note, not a chord tone
            scale = {0, 2, 3, 5, 7, 9, 10}
    elif "sus" in q:
        third = 4 if "add3" in q else 2 if "sus2" in q else 5
        seventh = 11 if major7 else 10 if re.search(r"7|9|11|13", own) else None
        dominant = seventh == 10
        scale = {0, 2, 4, 5, 7, 9, 11} if major7 else {0, 1, 4, 5, 7, 8, 10} if "b9" in q else {0, 2, 4, 5, 7, 9, 10}
        if third == 4:
            written.add(5)
    elif re.match(r"(7|9|11|13|alt|\+7|\+9|aug7)", q):
        third, seventh, dominant = 4, 10, True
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
    else:
        third = None if q == "5" else 4
        seventh = 9 if re.match(r"(maj)?6", q) else 11 if major7 else None
        scale = {0, 2, 4, 6, 8, 9, 11} if sharp5 else {0, 2, 4, 6, 7, 9, 11} if flat5 or "#11" in q else {0, 2, 4, 5, 7, 9, 11}

    tones = {0, fifth} | {x for x in (third, seventh) if x is not None} | ({5} if "add3" in q else set())
    for t in written:
        scale = scale - _INSTEAD.get(t, set())
    return _Reading(fifth, frozenset(tones), frozenset(scale | tones | written), dominant, third, seventh, tuple(sorted(written)))


@lru_cache(maxsize=1024)
def _harmony(root: str, quality: str, bass: str | None) -> Harmony:
    r = scales_mod.root_to_pc(root) or 0
    b = scales_mod.root_to_pc(bass) if bass else r
    b = r if b is None else b
    c = _intervals(quality)
    up = lambda xs: frozenset((r + x) % 12 for x in xs)
    return Harmony(b, r, (r + c.fifth) % 12, up(c.tones) | {b}, up(c.scale) | {b}, c.dominant, b != r, c.third, c.seventh, c.tensions)


def harmony_of(chord: ParsedChord) -> Harmony:
    return _harmony(chord.root, chord.quality, chord.bass)
