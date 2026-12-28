"""All 32 styles: written correctly, and playable in three, four and five."""
from __future__ import annotations

import random

import pytest

from backend.analysis.changes import parse_chord_symbol
from backend.bandbox.mixer import SLOTS
from backend.engine.bassist import HIGH, LOW, Bassist
from backend.engine.drummer import Drummer
from backend.engine.genres import DEFAULT, FOR_STYLE, GENRES, TEMPO_FOR_STYLE
from backend.engine.groove import KEYS, GrooveBassist, GrooveDrummer, player_for, steps_of
from backend.engine.style_reactive import BarContext, Intent

BASS, CHORDS, DRUMS = set("Rr5483 7aAx-.".replace(" ", "")), set("XxoA01234567-."), set("Xxo?.")
VOICINGS = {"rootless", "seventh", "shell", "triad", "power", "octave"}
CHART = [["Dm7"], ["G13b9", "C#7#9"], ["Cmaj7#11"], ["Cm/Bb", "F7sus"], ["Bm7b5"], ["E7alt"], ["Am"], ["Ab69", "G7"]]

every_style = pytest.mark.parametrize("g", GENRES.values(), ids=GENRES.keys())


def whole_bars(text, meter, steps):
    n = len(steps_of(text))
    return n > 0 and n % (meter * steps) == 0


# ----- as written ----------------------------------------------------------

def test_there_are_32_styles_and_every_name_leads_to_one():
    assert len(GENRES) == 32 and DEFAULT in GENRES and set(FOR_STYLE.values()) <= GENRES.keys()
    assert set(TEMPO_FOR_STYLE) <= set(FOR_STYLE)
    assert all(k == g.id for k, g in GENRES.items()) and len({g.name for g in GENRES.values()}) == 32


@every_style
def test_tempo_sounds_and_feels(g):
    assert g.low <= g.bpm <= g.high
    assert g.swing is None or 0.5 <= g.swing <= 0.75
    assert 0 <= g.floor < 1 and g.meter in (None, 3, 4, 5)
    assert all(0 <= n <= 127 for n in (g.kit, g.bass_sound, *(p.program for p in g.parts)))
    assert g.bass_feel in ("auto", "walk", "two", "broken", "pedal") and g.drum_feel in ("auto", "ride", "brushes", "hats")


@every_style
def test_the_bass_is_written_correctly(g):
    if g.bass is None:
        return
    assert g.bass.patterns and LOW <= g.bass.low < g.bass.centre < HIGH and HIGH - g.bass.low >= 12
    for text in g.bass.patterns:
        assert set(steps_of(text)) <= BASS, text
        assert whole_bars(text, g.bass.meter, g.bass.steps), text


def check_drum_lines(patterns, meter, steps):
    assert patterns
    for lines in patterns:
        assert lines and set(lines) <= KEYS.keys()
        for name, text in lines.items():
            assert set(steps_of(text)) <= DRUMS, (name, text)
            assert whole_bars(text, meter, steps), (name, text)


@every_style
def test_the_drums_are_written_correctly(g):
    if g.drums is not None:
        check_drum_lines(g.drums.patterns, g.drums.meter, g.drums.steps)


@every_style
def test_the_parts_are_written_correctly(g):
    slots = [p.slot for p in g.parts]
    assert len(slots) == len(set(slots)) and set(slots) <= set(SLOTS) - {"bass", "drums"}
    for p in g.parts:
        assert 0 <= p.pan <= 127 and p.length > 0 and p.strum >= 0 and 0 <= p.rests < 1 and 0 <= p.from_heat < 1
        if p.slot == "perc":
            check_drum_lines(p.patterns, p.meter, p.steps)
            continue
        assert p.patterns and p.voicing in VOICINGS
        assert 0 <= p.low < p.high <= 127 and p.high - p.low >= 12
        for text in p.patterns:
            assert set(steps_of(text)) <= CHORDS, (p.name, text)
            assert whole_bars(text, p.meter, p.steps), (p.name, text)
            assert set(steps_of(text)) - set("-."), (p.name, "never plays")


# ----- as played -----------------------------------------------------------

def bars(meter):
    chart = [[parse_chord_symbol(c) for c in bar] for bar in CHART]
    split = lambda c: [meter] if len(c) == 1 else [meter - meter // 2, meter // 2]
    for x in range(24):
        now, *ahead = (chart[(x + k) % len(chart)] for k in range(3))
        yield BarContext(x, now, split(now), ahead[0][0], meter, 120, x % len(chart), x * meter, [(c, split(c)) for c in ahead])


def plan(x, meter, bass, drums, rng):
    """One bar's plan, anywhere from quiet and sparse to hot and busy."""
    eighths = [n / 2 for n in range(2 * meter)]
    fill = rng.choice((0.0, 0.0, 1.0, 1.5, 2.5))
    return Intent(x, None, rng.uniform(0.1, 1), rng.random(), 0.6, bass, drums, "phrase" if fill else "", fill,
                  hits=tuple(rng.sample(eighths, rng.randrange(3))), driving=rng.random() < 0.5, section_start=x % 8 == 0,
                  phrase_end=x % 4 == 3, since_start=x % 8, risk=rng.uniform(-1, 1), locks=tuple(rng.sample(eighths, 2)))


@pytest.mark.parametrize("meter", [3, 4, 5])
@every_style
def test_everybody_stays_inside_the_bar(g, meter):
    for seed in range(3):
        rng = random.Random(seed)
        bassist = GrooveBassist(random.Random(seed), g.bass) if g.bass else Bassist(random.Random(seed))
        drummer = GrooveDrummer(random.Random(seed), g.drums) if g.drums else Drummer(random.Random(seed))
        parts = [(p, player_for(p, random.Random(seed))) for p in g.parts]
        heard = set()
        for ctx in bars(meter):
            bass = "groove" if g.bass else g.bass_feel if g.bass_feel != "auto" else rng.choice(("walk", "two", "broken", "pedal"))
            drums = "groove" if g.drums else g.drum_feel if g.drum_feel != "auto" else rng.choice(("ride", "brushes"))
            it = plan(ctx.bar_idx, meter, bass, drums, rng)
            for beat, length, pitch, _ in bassist.play(ctx, it):
                assert 0 <= beat < meter and length > 0 and LOW <= pitch < HIGH + 3, ("bass", ctx.bar_idx, beat, length, pitch)
                heard.add("bass")
            for s in drummer.play(ctx, it):
                assert 0 <= s.beat < meter and 0 <= s.key <= 127, ("drums", ctx.bar_idx, s)
                heard.add("drums")
            for p, player in parts:
                for cue in player.play(ctx, it):
                    assert 0 <= cue.beat < meter and cue.length > 0 and cue.delay_ms >= 0, (p.name, ctx.bar_idx, cue)
                    if p.length <= 1:                # longer is a string left to ring
                        assert cue.beat + cue.length <= meter + 0.01, (p.name, ctx.bar_idx, cue)
                    if p.slot != "perc":             # a pattern may reach an octave above the chord
                        assert p.low <= cue.pitch <= p.high + 12, (p.name, ctx.bar_idx, cue)
                    heard.add(p.slot)
        assert heard >= {"bass", "drums"}


@pytest.mark.parametrize("meter", [3, 4, 5])
@every_style
def test_every_part_gets_to_play(g, meter):
    for p in g.parts:
        player, rng = player_for(p, random.Random(1)), random.Random(1)
        assert any(player.play(ctx, plan(ctx.bar_idx, meter, "none", "none", rng)) for ctx in bars(meter)), p.name
