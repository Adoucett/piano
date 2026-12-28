"""Independent musicians: each with its own dice, personality, mood and memory,
reading a shared stage. ``test_same_notes.py`` proves that neutral ones still play
what the band always played; these check that the others do not.
"""
from __future__ import annotations

from statistics import mean
from types import SimpleNamespace

from backend.engine.bassist import Bassist
from backend.engine.genres import GENRES
from backend.engine.groove import GrooveBassist
from backend.engine.harmony import harmony_of
from backend.engine.musician import PERSONALITIES, Musician, Personality, Stage
from backend.engine.player_window import PlayerWindow
from backend.engine.style_reactive import BarContext, ReactiveBand, Tweaks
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


# ----- minds of their own --------------------------------------------------

BASS, DRUMS = PERSONALITIES["bass"], PERSONALITIES["drums"]


def gig(genre=None, bars=36, seed=1, who=None, off=(), velocity=82, tweaks=None):
    """Bars played while somebody comps: [(context, events, band's bassist's plan, drummer's plan)].
    The comping arrives as it would live, not all at once."""
    window = PlayerWindow(82)
    window.set_grid(0.0, 0.0, 60 / 140)
    band = ReactiveBand(window, BLUES.hints, seed=seed, genre=GENRES[genre] if genre else None,
                        personalities=who, present=lambda slot: slot not in off, tweaks=tweaks)
    notes, out = sorted(comping(bars, velocity)), []
    for x in range(bars):
        c = ctx(x)
        while notes and notes[0][0] < c.start_beat - band.lookahead_beats:
            window.add(*notes.pop(0))
        out.append((c, band.bar_events(c), band._bass.now, band._drum.now))
    return out


def notes_of(result, slot):
    return [(c.bar_idx, e.t_offset_ms, e.pitch, e.velocity) for c, evs, _, _ in result for e in evs if e.channel_kind == slot]


def test_a_new_personality_leaves_everybody_else_alone():
    plain, other = gig("bossa"), gig("bossa", who={"guitar": PERSONALITIES["part"]["driving"]})
    assert notes_of(plain, "guitar") != notes_of(other, "guitar")
    for slot in ("bass", "drums", "keys"):
        assert notes_of(plain, slot) == notes_of(other, slot)


def test_two_bassists_play_one_tune_differently():
    anchor, explorer = (gig(who={"bass": BASS[k]}) for k in ("anchor", "explorer"))
    a, e = notes_of(anchor, "bass"), notes_of(explorer, "bass")
    assert len(e) > 1.3 * len(a)                                     # says more
    assert mean(n[2] for n in e) > mean(n[2] for n in a) + 3         # and says it higher


def test_an_adventurous_bassist_still_plays_the_changes():
    for c, evs, _, _ in gig(who={"bass": BASS["explorer"]}):
        h = harmony_of(c.chords[0])
        first = [e for e in evs if e.channel_kind == "bass" and abs(e.t_offset_ms) < 60]
        assert all(e.pitch % 12 in {*h.tones, h.bass} for e in first)
        assert all(28 <= e.pitch < 52 for e in evs if e.channel_kind == "bass")


def test_time_feel_moves_one_player_and_not_the_grid():
    def lean(result):
        return mean(ms for _, ms, pitch, _ in notes_of(result, "drums") if abs(ms) < 60 and pitch < 108)
    assert 5 < lean(gig(who={"drums": DRUMS["late-night"]})) - lean(gig()) < 13


def test_a_bassist_without_a_drummer_keeps_the_time():
    together, alone = gig(), gig(off=("drums",))
    walked = lambda r: sum(b.bass == "walk" for _, _, b, _ in r)
    assert walked(together) == 0 and walked(alone) == len(alone)
    assert len(notes_of(alone, "bass")) > len(notes_of(together, "bass"))


def test_the_bass_feel_the_player_chose_is_kept_without_a_drummer():
    assert {b.bass for _, _, b, _ in gig(off=("drums",), tweaks=Tweaks(bass="two"))} == {"two"}


def test_a_drummer_without_a_bassist_plays_the_kick_louder():
    kick = lambda r: mean(v for _, _, pitch, v in notes_of(r, "drums") if pitch == 36)
    assert kick(gig(off=("bass",))) > kick(gig()) + 6


def test_nobody_trades_with_a_drummer_who_is_not_there():
    assert any(d.solo for *_, d in gig(tweaks=Tweaks(trade=4)))
    assert not any(d.solo for *_, d in gig(tweaks=Tweaks(trade=4), off=("drums",)))


def test_partners_meet_on_the_kick():
    def met(result):
        hits = [0, 0]
        for _, evs, _, _ in result:
            at = lambda e: round(e.t_offset_ms / (15_000 / 140))
            bass = {at(e) for e in evs if e.channel_kind == "bass"}
            kicks = [at(e) for e in evs if e.channel_kind == "drums" and e.pitch == 36 and e.velocity >= 40 and at(e) % 4]
            hits[0] += sum(k in bass for k in kicks)
            hits[1] += len(kicks)
        return hits[0] / hits[1]
    assert met(gig("funk", who={"bass": BASS["partner"]})) > 0.95 > met(gig("funk"))


def test_mood_warms_up_over_a_chorus_and_cools_down():
    m = Musician("drums", None, "drums", Personality(moodiness=1.0))
    m._dice = SimpleNamespace(gauss=lambda a, b: 0.0)
    for heat, better in ((0.9, lambda now, was: now > was), (0.3, lambda now, was: now < was)):
        for _ in range(24):
            was = m.mood
            m._drift(SimpleNamespace(heat=heat))
            assert better(m.mood, was) and -1 <= m.mood <= 1


def test_a_style_change_keeps_the_people():
    band, _ = band_with(GENRES["medium-swing"])
    band.set_personality("bass", BASS["driver"])
    band._bass.mood = 0.5
    band.set_genre(GENRES["funk"])
    assert band._bass.personality is BASS["driver"] and band._bass.mood == 0.5


def test_every_personality_can_play_every_style_and_an_ending():
    for name, genre in GENRES.items():
        for k in range(5):
            pick = lambda kind: list(PERSONALITIES[kind].values())[k % len(PERSONALITIES[kind])]
            who = {"bass": pick("bass"), "drums": pick("drums"), **{p.slot: pick("part") for p in genre.parts}}
            window = PlayerWindow(82)
            window.set_grid(0.0, 0.0, 60 / genre.bpm)
            band = ReactiveBand(window, BLUES.hints, seed=k, genre=genre, personalities=who, tweaks=Tweaks(drive=True))
            band._safely = lambda play, *args: play(*args)            # a mistake must show here
            bpb = genre.meter or 4
            for x in range(9):
                evs = band.bar_events(ctx(x, bpb=bpb, bpm=genre.bpm, last=x == 8))
                assert evs and all(0 < e.velocity < 128 and 0 <= e.pitch < 128 for e in evs), (name, k, x)
