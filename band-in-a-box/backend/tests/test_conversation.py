"""Musicians with something to say: answering, holding, breaking the time up, and trios
learned from records. Neutral ones are covered by ``test_same_notes.py``."""
from __future__ import annotations

import random

import pytest

from backend.engine import conversation as talk
from backend.engine.bassist import Bassist
from backend.engine.genres import GENRES
from backend.engine.harmony import harmony_of
from backend.engine.musician import PERSONALITIES, TRIOS, Personality, personality, register
from backend.engine.player_window import PlayerWindow
from backend.engine.style_reactive import BarContext, ReactiveBand, Tweaks
from backend.tests.test_live_band import BLUES
from backend.analysis.changes import parse_chord_symbol

PHRASE = ((0.0, 62), (0.5, 65), (1.0, 69), (1.5, 67), (2.5, 64))


def ctx(bar, chord="Dm7", after="G7", bpb=4):
    c, n = parse_chord_symbol(chord), parse_chord_symbol(after)
    return BarContext(bar, [c], [bpb], n, bpb, 130, bar, float(bar * bpb))


def band_of(trio="mehldau", seed=3, **traits):
    window = PlayerWindow(82)
    window.set_grid(0.0, 0.0, 60 / 130)
    who = {"bass": personality("bass", TRIOS[trio].bass), "drums": personality("drums", TRIOS[trio].drums)}
    if traits:
        who["bass"] = Personality("test", **traits)
    return ReactiveBand(window, None, seed=seed, genre=GENRES["medium-swing"], tweaks=Tweaks(), personalities=who), window


def play(band, window, bars, talks):
    """Perform bars as they come: only what has been played by then is known."""
    said = []
    for b in range(bars):
        now = b * 4 - 0.9
        if b and talks(b - 1):
            for q, key in PHRASE:
                window.add((b - 1) * 4 + q, 80, key)
                window.release((b - 1) * 4 + q + 0.3, key)
        out = band.bar_events(ctx(b))
        said.append((band._bass.saying, band._drum.saying, out, now))
    return said


def test_the_bass_answers_only_in_the_gaps():
    band, window = band_of(sings=1.0)
    got = play(band, window, 24, lambda b: b % 4 < 2)
    sang = [b for b, (bass, *_ ) in enumerate(got) if bass == "sing"]
    assert sang
    for b in sang:                                   # nothing of his had sounded for a while
        assert window.silence(b * 4 - 0.9) >= talk.ROOM


def test_an_answer_belongs_to_the_chord_and_keeps_the_downbeat():
    for told in range(6):
        p = Bassist(random.Random(told))
        c = ctx(0)
        written = [(0.0, 0.9, 38, 3), (1.0, 0.9, 41, 1), (2.0, 0.9, 45, 3), (3.0, 0.9, 44, 1)]
        out = talk.sing(p, c, written, PHRASE, random.Random(told), told)
        h = harmony_of(c.chords[0])
        assert out[0][0] == 0.0 and out[0][2] == 38
        assert out != written and all(n[2] % 12 in h.scale | h.tones for n in out)
        assert out[-1][2] % 12 in h.tones
        assert all(talk.SING_LOW <= n[2] <= talk.SING_HIGH for n in out[1:])
        assert all(a[0] + a[1] <= b[0] + 0.01 for a, b in zip(out, out[1:]))     # one string at a time
        keys = [n[2] for n in out[1:]]
        assert not any(a == b == c for a, b, c in zip(keys, keys[1:], keys[2:]))


def test_an_idea_told_again_is_not_the_same_notes():
    told = [tuple(talk.sing(Bassist(random.Random(1)), ctx(0), [(0.0, 0.9, 38, 3)], PHRASE, random.Random(1), k)) for k in range(4)]
    assert len(set(told)) == 4


def test_a_held_note_belongs_to_every_chord_over_it():
    band, window = band_of(holds=1.0)
    held = 0
    for b in range(32):
        for q in (0, 1, 2, 2.9):                     # he keeps playing, so there is no gap to answer
            window.add(b * 4 + q - 4, 80, 62)
        band.bar_events(ctx(b, *(("Dm7", "G7") if b % 2 == 0 else ("G7", "Dm7"))))
        if band._bass.saying == "hold":
            held += 1
            assert talk.fits(band._bass.held[1], ctx(b, "Dm7" if b % 2 == 0 else "G7").chords)
    assert held >= talk.HELD_BARS


@pytest.mark.parametrize("trio", list(TRIOS))
def test_a_bar_taken_back_never_happened(trio):
    talks = lambda b: b % 3 == 0
    a, wa = band_of(trio)
    b, wb = band_of(trio)
    for bar in range(20):
        for w in (wa, wb):
            if bar and talks(bar - 1):
                for q, key in PHRASE:
                    w.add((bar - 1) * 4 + q, 80, key)
        undo = b.save()
        b.bar_events(ctx(bar))
        undo()
        assert a.bar_events(ctx(bar)) == b.bar_events(ctx(bar))


def test_every_trio_can_play_every_style():
    for genre in GENRES.values():
        for trio in TRIOS.values():
            window = PlayerWindow(82)
            band = ReactiveBand(window, None, seed=1, genre=genre, personalities={
                "bass": personality("bass", trio.bass), "drums": personality("drums", trio.drums)})
            band._safely = lambda f, *args: f(*args)     # let mistakes out
            bpb = genre.meter or 4
            for bar in range(12):
                window.add(bar * bpb - 3.5, 80, 65)
                assert band.bar_events(ctx(bar, bpb=bpb))


def test_a_learned_trio_joins_and_a_broken_one_does_not():
    from backend.bandbox.study import learn
    walks = {"bars": 64, "bass_notes": 4.8, "bass_beats": 0.93, "bass_off": 1.1}
    open_ = {"bars": 64, "bass_notes": 3.4, "bass_beats": 0.5, "bass_off": 1.9}
    a, b = learn([walks], "peterson", "Walkers"), learn([open_], "evans", "Talkers")
    assert a["bass"]["opens"] < 0 < b["bass"]["opens"] and a["bass"]["busyness"] > b["bass"]["busyness"]
    try:
        register("my-walkers", a)
        assert TRIOS["my-walkers"].name == "Walkers" and personality("bass", "my-walkers").opens < 0
        with pytest.raises(ValueError):
            register("mehldau", a)
        with pytest.raises((KeyError, TypeError)):
            register("my-broken", {"name": "x", "about": "", "bass": {}})
        assert "my-broken" not in TRIOS
    finally:
        TRIOS.pop("my-walkers", None)
        for kind in ("bass", "drums"):
            PERSONALITIES[kind].pop("my-walkers", None)


def test_a_figure_is_remembered_only_when_the_bar_is_over():
    band, window = band_of()
    for q in (0, 1.5, 3.5):
        window.add(q, 80, 60)
    assert band._his_figure(ctx(1))[0] == ()             # that bar is still sounding when bar 1 is written
    assert band._his_figure(ctx(2))[0] == (0, 1.5, 3.5)


def test_a_left_hand_mistaken_for_a_bass_teaches_nothing():
    from backend.bandbox.study import believable
    assert believable({"bass_notes": 4.96, "bass_off": 1.18})
    assert not believable({"bass_notes": 7.27, "bass_off": 4.45})        # what a real record gave, 28 December


def test_a_chart_that_changes_meter_gets_the_one_it_is_mostly_in():
    from backend.analysis.ireal_form import main_time
    assert main_time("[T34C,D,E |T44F |G |A |T24D7 |T44C Z") == (4, 4)
    assert main_time("[T44C |T24D |E |F Z") == (2, 4)
    assert main_time("[T44C |D |T24D |E |F Z") == (4, 4)                 # more bars of two, but less time
    assert main_time("[T34C |D |E Z") == (3, 4) and main_time("C |D Z") is None


def test_a_waltz_has_one_hat_and_one_feathered_kick():
    from backend.engine.drummer import HAT, KICK, Stroke
    bar = [Stroke(0, KICK, 20, "kick"), Stroke(1, HAT, 50, "time"), Stroke(2, HAT, 50, "time"), Stroke(2, KICK, 20, "kick"), Stroke(2, KICK, 70, "comp")]
    assert talk.waltz_time(bar) == [bar[0], bar[1], bar[4]]
