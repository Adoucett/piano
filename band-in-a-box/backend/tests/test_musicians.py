"""The musician seam: each player is its own musician with a memory, reading a
shared stage. These check the structure, not the sound; ``test_same_notes.py``
proves the sound is unchanged.
"""
from __future__ import annotations

from types import SimpleNamespace

from backend.engine.bassist import Bassist
from backend.engine.genres import GENRES
from backend.engine.groove import GrooveBassist
from backend.engine.musician import Musician, Personality, Stage
from backend.engine.player_window import PlayerWindow
from backend.engine.style_reactive import BarContext, ReactiveBand
from backend.tests.test_live_band import BLUES, comping


# ----- building a band to drive by hand ------------------------------------

def band_with(genre=None, seed=1):
    window = PlayerWindow(82)
    window.set_grid(0.0, 0.0, 60 / 140)
    for beat, vel in comping(40):
        window.add(beat, vel)
    return ReactiveBand(window, BLUES.hints, seed=seed, genre=genre), window


def ctx(x, bpb=4, bpm=140, start=None, last=False):
    chords, *ahead = (BLUES.bars[(x + k) % BLUES.length] for k in range(3))
    split = lambda c: [bpb] if len(c) == 1 else [bpb - bpb // 2, bpb // 2]
    return BarContext(x, chords, split(chords), ahead[0][0], bpb, bpm, x % BLUES.length,
                      x * bpb if start is None else start, [(c, split(c)) for c in ahead], last)


# ----- the Stage and a neutral Musician, on their own ----------------------

class FakePart:
    def __init__(self):
        self.calls = []

    def play(self, ctx, it, density=1.0):
        self.calls.append((ctx, it, density))
        return ["cue"]

    def ending(self, ctx, it):
        return ["end"]


def stage_for(plan, bar=0, density=1.0):
    return Stage(SimpleNamespace(bar_idx=bar), None, plan, None, None, comp_density=density)


def test_a_neutral_musician_passes_the_plan_straight_through():
    part = FakePart()
    m = Musician("keys", part, "part", Personality())
    s = stage_for("PLAN", density=0.7)
    assert m.decide(s) == "PLAN"
    assert m.play(s) == ["cue"]
    assert part.calls[0][1] == "PLAN" and part.calls[0][2] == 0.7      # the plan and density reach the player


def test_a_drummer_chooses_play_or_solo_from_the_plan():
    class FakeDrums:
        def play(self, ctx, it):
            return ["play"]

        def solo(self, ctx, it, bar, of):
            return [f"solo {bar}/{of}"]

    m = Musician("drums", FakeDrums(), "drums")
    assert m.play(stage_for(SimpleNamespace(solo=None))) == ["play"]
    assert m.play(stage_for(SimpleNamespace(solo=(1, 4)))) == ["solo 1/4"]


def test_the_stage_shows_what_each_musician_published():
    s = stage_for("PLAN", bar=5)
    m = Musician("bass", FakePart(), "bass")
    m.remember(s, ["a", "b"], "fill")
    assert s.played["bass"] == ["a", "b"] and s.announced["bass"] == "fill"
    assert m.memory[-1] == (5, ["a", "b"])


def test_a_musician_remembers_only_the_last_four_bars():
    m = Musician("bass", FakePart(), "bass")
    for i in range(6):
        m.remember(stage_for(None, bar=i), [i])
    assert [bar for bar, _ in m.memory] == [2, 3, 4, 5]


# ----- the band wires them up ----------------------------------------------

def test_the_band_hires_one_musician_per_player():
    band, _ = band_with(GENRES["bossa"])
    slots = [m.slot for m in band.musicians]
    assert slots[:2] == ["bass", "drums"]
    assert band._bass.player is band._bassist and band._drum.player is band._drummer
    assert set(slots) >= {"bass", "drums", "guitar", "keys"}          # bossa brings its own parts


def test_playing_a_bar_fills_each_musicians_memory():
    band, _ = band_with(GENRES["bossa"])
    for x in range(6):
        band.bar_events(ctx(x))
    assert len(band._bass.memory) == 4 and band._bass.memory[-1][0] == 5
    assert len(band._drum.memory) == 4
    assert all(len(m.memory) >= 1 for m in band._part_musicians)


def test_a_jump_back_forgets_the_recent_bars():
    band, _ = band_with()
    for x in range(8):
        band.bar_events(ctx(x))
    assert len(band._bass.memory) == 4
    band.bar_events(ctx(3))                                           # the clock sought backwards
    assert [bar for bar, _ in band._bass.memory] == [3]              # cleared, then this bar kept


def test_reset_hires_fresh_musicians_with_empty_memory():
    band, _ = band_with()
    for x in range(5):
        band.bar_events(ctx(x))
    old = band._bassist
    band.reset()
    assert band._bassist is not old
    assert all(len(m.memory) == 0 for m in band.musicians)


def test_a_style_change_swaps_the_players():
    band, _ = band_with(GENRES["medium-swing"])                      # the jazz trio: improvising players
    assert isinstance(band._bassist, Bassist) and not isinstance(band._bassist, GrooveBassist)
    assert {m.slot for m in band._part_musicians} >= {"keys"}
    band.set_genre(GENRES["bossa"])                                  # a groove style with its own band
    assert isinstance(band._bassist, GrooveBassist)
    assert {m.slot for m in band._part_musicians} >= {"guitar", "perc"}
    assert band._bass.player is band._bassist                        # the musician follows the new player


def test_one_musicians_mistake_does_not_silence_the_others():
    band, _ = band_with(GENRES["bossa"])
    for m in band._part_musicians:                                   # every comping part throws
        m.player.play = lambda *a, **k: 1 / 0
    kinds = {e.channel_kind for e in band.bar_events(ctx(3))}
    assert {"bass", "drums"} <= kinds

    band2, _ = band_with()                                           # and a broken drummer
    band2._drummer.play = lambda *a, **k: 1 / 0
    assert any(e.channel_kind == "bass" for e in band2.bar_events(ctx(3)))
