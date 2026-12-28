"""Chord symbols: what the bass and the chording instruments make of them."""
from __future__ import annotations

import random
from statistics import mean

import pytest

from backend.analysis.changes import parse_chord_symbol
from backend.bandbox.songs import _catalog, from_standard
from backend.engine.genres import GENRES
from backend.engine.groove import BassGroove, Comper, GrooveBassist, Part, colours, voice
from backend.engine.harmony import harmony_of, not_understood, plain_symbol
from backend.engine.style_reactive import BarContext, Intent

ROOTS = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
KINDS = ("rootless", "seventh", "shell", "triad", "power", "octave")
DEGREE = {"1": 0, "b9": 1, "9": 2, "b3": 3, "#9": 3, "3": 4, "11": 5, "#11": 6, "b5": 6, "5": 7, "#5": 8, "b13": 8, "b6": 8,
          "13": 9, "6": 9, "bb7": 9, "b7": 10, "7": 11}

# Every quality in the songbook: (what a rootless voicing must have, what it must not).
SONGBOOK = {
    "": ("3 5", "b3 b7 7 11"), "maj": ("3 7", "b7"), "maj7": ("3 5 7 9", "b7 11"), "maj9": ("3 7 9", "b7 11"), "maj13": ("3 7 13", "b7 11"),
    "6": ("3 5 6", "b7 7"), "69": ("3 6 9", "b7 7"), "add9": ("3 5 9", "b7 7 6"), "+": ("3 #5", "5 b7 7 6"),
    "maj7#11": ("3 7 #11", "11 b7 5"), "maj9#11": ("3 7 9 #11", "11 b7"), "maj7#5": ("3 7 #5", "5 b7"),
    "7": ("3 5 b7 9", "7 b9 #9 11"), "9": ("3 b7 9", "7 b9 #9 11"), "13": ("3 b7 13", "7 b13 b9 #9 11"),
    "7b9": ("3 b7 b9", "9 7"), "7#9": ("3 b7 #9", "b9 9 7"), "7b9#9": ("3 b7", "9 7"), "7#11": ("3 b7 #11", "11 5 7"),
    "9#11": ("3 b7 9 #11", "11 7"), "13#11": ("3 b7 #11 13", "11 5 b13 7"), "13b9": ("3 b7 b9 13", "9 b13 7"), "13#9": ("3 b7 #9 13", "9 b9 b13 7"),
    "7b13": ("3 b7 b13", "5 13 7"), "7b9b13": ("3 b7 b9 b13", "9 13 7"), "7#5": ("3 b7 #5", "5 7"), "9#5": ("3 b7 9 #5", "5 7"),
    "7b5": ("3 b7 b5", "5 7"), "9b5": ("3 b7 9 b5", "5 7"), "7b9#5": ("3 b7 b9 #5", "9 5"), "7#9#5": ("3 b7 #9 #5", "9 b9 5"),
    "7b9b5": ("3 b7 b9 b5", "9 5"), "7#9b5": ("3 b7 #9 b5", "9 b9 5"), "7b9#11": ("3 b7 b9 #11", "9 11 5"), "7#9#11": ("3 b7 #9 #11", "9 b9 11 5"),
    "7alt": ("3 b7 #5", "9 5 13"),
    "sus": ("11 5", "3 b3 b7 7"), "sus2": ("9 5", "3 b3 11 b7 7"), "7sus": ("11 b7", "3 b3 7"), "9sus": ("11 b7 9", "3 b3 7"),
    "13sus": ("11 b7 13", "3 b3 7 b13"), "7b9sus": ("11 b7 b9", "3 b3 9"), "7b13sus": ("11 b7 b13", "3 b3 13 5"), "7susadd3": ("3 11 b7", "7"),
    "m": ("b3 5", "3 b7 7 6"), "m7": ("b3 5 b7 9", "3 7"), "m9": ("b3 b7 9", "3 7"), "m11": ("b3 b7 11", "3 7"), "m6": ("b3 5 6", "3 b7 7"),
    "m69": ("b3 6 9", "3 b7 7"), "mmaj7": ("b3 7", "3 b7"), "mb6": ("b3 5 b6", "3 b7 6"), "m#5": ("b3 #5", "3 5 b7 6"),
    "m7b5": ("b3 b5 b7", "3 5 b9"), "m9b5": ("b3 b5 b7 9", "3 5"), "dim": ("b3 b5", "3 5 b7"), "dim7": ("b3 b5 bb7", "3 5 b7"),
    "dimmaj7": ("b3 b5 7", "3 5 b7 bb7"), "*-maj*": ("b3 7", "3 b7"),
}
# Spellings people type that the songbook does not have.
TYPED = {
    "5": ("1 5", "3 b3 b7 7 6 9"), "6/9": ("3 6 9", "b7 7"), "alt": ("3 b7 #5", "9 5"), "(#11)": ("3 #11", "11"), "maj7(#11)": ("3 7 #11", "11"),
    "^7#11": ("3 7 #11", "11"), "-7": ("b3 b7", "3"), "h7": ("b3 b5 b7", "3"), "madd9": ("b3 5 9", "3 b7 7"), "maj6": ("3 5 6", "b7 7"),
    "add11": ("3 11", "b7 7"), "7sus4": ("11 b7", "3"), "7sus2": ("9 b7", "3 11"), "maj7sus4": ("11 7", "3 b7"), "11": ("3 b7 11", "7"),
    "m13": ("b3 b7 13", "3 b13"), "m11b5": ("b3 b5 b7 11", "3 5"), "m7#5": ("b3 #5 b7", "3 5"), "m7b9": ("b3 b7 b9", "3 9"),
    "mmaj9": ("b3 7 9", "3 b7"), "9b13": ("3 b7 9 b13", "b9 5"), "+7": ("3 #5 b7", "5"), "+maj7": ("3 #5 7", "5 b7"), "*-^*": ("b3 7", "3 b7"),
}
ALL = SONGBOOK | TYPED


def chord(symbol):
    return harmony_of(parse_chord_symbol(plain_symbol(symbol)))


def pcs(names, root=0):
    return {(DEGREE[n] + root) % 12 for n in names.split()}


def above(xs, root):
    return [(x - root) % 12 for x in xs]


# ----- the notes of each chord ---------------------------------------------

@pytest.mark.parametrize("quality", ALL)
def test_a_voicing_has_what_the_symbol_says(quality):
    must, never = ALL[quality]
    for r, root in enumerate(ROOTS):
        got = colours(chord(root + quality), "rootless")
        assert pcs(must, r) <= set(got), (root, above(got, r))
        assert not pcs(never, r) & set(got), (root, above(got, r))
        assert len(got) == len(set(got)) <= 4


@pytest.mark.parametrize("quality", ALL)
def test_every_key_is_the_same_chord_moved(quality):
    def shape(root):
        h = chord(root + quality)
        return ({*above(h.tones, h.root)}, {*above(h.scale, h.root)}, *above([h.fifth, h.bass], h.root), h.dominant, h.third, h.seventh,
                h.tensions, [above(colours(h, k), h.root) for k in KINDS])
    first = shape("C")
    assert all(shape(root) == first for root in ROOTS)


@pytest.mark.parametrize("quality", ALL)
def test_chord_tones_and_tensions_are_in_the_scale(quality):
    h = chord("C" + quality)
    assert h.tones <= h.scale and {h.root, h.fifth, h.bass} <= h.tones
    assert set(h.tensions) <= h.scale


@pytest.mark.parametrize("quality", ALL)
def test_third_and_seventh_are_kept(quality):
    h = chord("C" + quality)
    guides = {x for x in (h.third, h.seventh) if x is not None}
    for kind in ("rootless", "seventh", "shell"):
        assert guides <= set(colours(h, kind)), kind
    assert guides <= h.tones


@pytest.mark.parametrize("quality", ALL)
def test_no_part_plays_against_a_bent_fifth(quality):
    """A plain fifth or eleventh next to a #11 or b13 in another instrument would rub."""
    h = chord("C" + quality)
    if h.seventh is None or h.seventh == 8:
        return
    for kind in ("rootless", "seventh", "shell"):
        got = set(colours(h, kind))
        assert not (7 in got and set(h.tensions) & {6, 8}), kind
        assert not (5 in got and 6 in h.tensions), kind


def test_unchanged_chords_keep_their_notes_in_order():
    """These were right before tensions were read, and recorded bars depend on them."""
    want = {"": [4, 7, 9, 2], "6": [4, 7, 9, 2], "69": [4, 7, 9, 2], "maj7": [4, 7, 11, 2], "maj9": [4, 7, 11, 2], "7": [4, 7, 10, 2],
            "9": [4, 7, 10, 2], "7b9": [4, 7, 10, 1], "7b9#9": [4, 7, 10, 1], "7#5": [4, 8, 10, 2], "7b5": [4, 6, 10, 2], "7alt": [4, 8, 10, 1],
            "7b9#5": [4, 8, 10, 1], "maj7#5": [4, 8, 11, 2], "m7": [3, 7, 10, 2], "m9": [3, 7, 10, 2], "m6": [3, 7, 9, 2], "m7b5": [3, 6, 10, 0],
            "mmaj7": [3, 7, 11, 2], "dim7": [3, 6, 9, 0], "dim": [3, 6, 9, 0], "7sus": [5, 7, 10, 2], "7b9sus": [5, 7, 10, 1], "sus": [5, 7, 9, 2]}
    assert {q: colours(chord("C" + q), "rootless") for q in want} == want
    assert colours(chord("C7b9"), "seventh") == [0, 4, 7, 10] and colours(chord("C7b9"), "shell") == [4, 10, 7]


def test_a_minor_triad_has_no_seventh_but_the_bass_may_pass_through_one():
    h = chord("Cm")
    assert h.tones == {0, 3, 7} and h.seventh is None and 10 in h.scale
    bass = GrooveBassist(random.Random(1), BassGroove(("7-------",), steps=2))
    c = parse_chord_symbol("Cm")
    note, = bass.play(BarContext(0, [c], [4], c, 4, 120, 0, 0.0), Intent(0, None, 0.5, 0.5, 0.5, "groove", "none"))
    assert note[2] % 12 == 10


def test_a_tension_is_nothing_to_the_bass():
    """C7 and C13 are one chord to the bass player, but not to the pianist."""
    a, b = chord("C7"), chord("C13")
    assert a == b and a.tensions != b.tensions
    part = Part("keys", "x", 0, ("x---x---",))
    bar = [parse_chord_symbol(x) for x in ("C7", "C13")]
    ctx = BarContext(0, bar, [2, 2], bar[0], 4, 120, 0, 0.0)
    cues = Comper(random.Random(1), part).play(ctx, Intent(0, None, 0.5, 0.5, 0.5, "none", "none"))
    assert 9 not in {c.pitch % 12 for c in cues if c.beat < 2} and 9 in {c.pitch % 12 for c in cues if c.beat >= 2}


# ----- slash chords --------------------------------------------------------

@pytest.mark.parametrize("symbol, bass, root", [
    ("C/E", 4, 0), ("Cm/Bb", 10, 0), ("Dbmaj7#11/Ab", 8, 1), ("Dm7/G", 7, 2), ("F7sus/A", 9, 5), ("Ddim7/Db", 1, 2), ("C5/E", 4, 0)])
def test_the_slash_bass_is_kept(symbol, bass, root):
    h = chord(symbol)
    assert (h.bass, h.root, h.slash) == (bass, root, True)
    assert bass in h.tones <= h.scale


def test_the_slash_bass_does_not_change_the_chord_above_it():
    assert 4 not in colours(chord("C7sus/E"), "rootless")            # still no major third in a sus
    assert 9 in colours(chord("Cdim7/B"), "rootless")                # nor another seventh
    assert 1 in colours(chord("C7b9/D"), "rootless") and 2 not in colours(chord("C7b9/D"), "rootless")
    assert 10 in colours(chord("Cm/Bb"), "rootless")                 # but a triad may take its seventh from there


# ----- what is not read ----------------------------------------------------

def test_what_is_not_understood_is_said():
    assert not_understood(ALL) == []
    strange = ["2", "7+9", "7no3", "blah", "m7sus", "7-9"]
    assert not_understood(strange) == sorted(strange)


def test_the_starred_quality_is_minor_major():
    """iReal writes a quality typed by hand between stars. Martha's Prize, in C minor, opens on C*-^*."""
    assert plain_symbol("C*-^*") == "Cmmaj7"
    assert harmony_of(parse_chord_symbol("C*-maj*")) == chord("Cm(maj7)")     # as older saved songs have it


def test_the_whole_songbook_is_understood():
    if not _catalog():
        pytest.skip("no songbook on this machine")
    symbols = {c for i, t in _catalog().items() for bar in from_standard(t, i)["bars"] for c in bar.split()}
    parsed = {s: parse_chord_symbol(s) for s in symbols}
    qualities = {c.quality for c in parsed.values()}
    assert not_understood(qualities) == [] and qualities <= SONGBOOK.keys() | {"mmaj7", "mmaj9", "madd9", "11", "5", "9+"}
    for s, c in parsed.items():
        h = harmony_of(c)
        assert h.tones <= h.scale and h.bass in h.tones, s
        assert h.slash == (c.bass is not None and h.bass != h.root), s
        if h.third in (5, 2):
            assert (h.root + 4) % 12 not in colours(h, "rootless"), s


# ----- on the keyboard -----------------------------------------------------

RANGES = sorted({(p.voicing, p.low, p.high) for g in GENRES.values() for p in g.parts if p.slot != "perc"})


@pytest.mark.parametrize("kind, low, high", RANGES)
def test_voicings_fit_every_part_in_every_key(kind, low, high):
    rng, before = random.Random(1), []
    for quality in ALL:
        for root in ROOTS:
            h = chord(root + quality)
            before = voice(h, kind, low, high, before, rng)
            assert all(low <= p <= high for p in before), (root + quality, before)
            assert sorted(p % 12 for p in before) == sorted(colours(h, kind)), (root + quality, before)


@pytest.mark.parametrize("changes", [
    "Dm7 G13 Cmaj7#11 A7#9 Dm9 G7b9b13 Cmaj9 C69", "Cm Cmmaj7 Cm7 Cm6 Fm11 Bb13#11 Ebmaj7 G7#9#5", "Gm7b5 C7b9 Fm Bb7sus Bb13b9 Eb6 Abmaj7 Db9#11"])
def test_the_hand_moves_little(changes):
    for seed in range(8):
        rng, before, moves = random.Random(seed), [], []
        for symbol in changes.split() * 2:
            now = voice(chord(symbol), "rootless", 53, 72, before, rng)
            if before:
                moves.append(mean(min(abs(p - b) for b in before) for p in now))
                assert abs(now[-1] - before[-1]) <= 7, (symbol, before, now)
            before = now
        assert mean(moves) < 2


def test_the_same_notes_roll_the_same_dice():
    a, b = random.Random(5), random.Random(5)
    assert voice(chord("C7"), "rootless", 53, 72, [], a) == voice(chord("C9"), "rootless", 53, 72, [], b)
    assert a.random() == b.random()
