"""Ideas the band starts by itself: in the harmony, for as long as it said, and no trace otherwise."""
from __future__ import annotations

import random
from dataclasses import replace

import pytest

from backend.analysis.changes import parse_chord_symbol
from backend.engine import ideas
from backend.engine.genres import GENRES
from backend.engine.harmony import harmony_of
from backend.engine.player_window import PlayerWindow
from backend.engine.style_reactive import BarContext, BarHint, ReactiveBand, Tweaks

RIFF = ((0.0, 0), (1.5, 3), (2.5, 7), (3.5, 5))
BARS = ["Dm7", "G7", "Cmaj7", "A7"]


def play(idea=(), genre="medium-swing", bars=12, meter=4):
    band = ReactiveBand(PlayerWindow(), [BarHint(start=i == 0) for i in range(4)], genre=GENRES[genre], tweaks=Tweaks(idea=idea, interplay=True, drive=True), seed=3)
    seen, out = [], []
    band.on_bar = seen.append
    for b in range(bars):
        c = [parse_chord_symbol(BARS[b % 4])]
        out.append(band.bar_events(BarContext(bar_idx=b, chords=c, splits=[meter], next_chord=parse_chord_symbol(BARS[(b + 1) % 4]), bpm=120, beats_per_bar=meter, form_pos=b % 4, start_beat=b * meter)))
    return out, seen


def of(events, *kinds):
    return [e for e in events if e.channel_kind in kinds]


def test_a_riff_calls_and_then_leaves_room():
    out, seen = play(("riff", 4, 4, RIFF))
    assert [i.idea for i in seen[3:9]] == ["", "riff", "answer", "riff", "answer", ""]
    for b in (4, 6):
        assert len(of(out[b], "bass")) == 4
        assert {e.pitch % 12 for e in of(out[b], "bass")} <= harmony_of(parse_chord_symbol(BARS[b % 4])).scale | harmony_of(parse_chord_symbol(BARS[b % 4])).tones
    assert play()[0][:4] == out[:4]


@pytest.mark.parametrize("genre", ["medium-swing", "bossa", "funk", "even-eighths"])
def test_a_break_is_silent_and_the_drums_bring_them_back(genre):
    out, _ = play(("break", 4, 2, ()), genre)
    assert all(e.t_offset_ms < 120 for e in out[4])
    assert all(e.channel_kind in ("drums", "perc") and e.t_offset_ms > 1300 for e in out[5])
    assert of(out[6], "bass") and of(out[6], "drums")


def test_one_of_them_stops():
    drums, bass = play(("drums_out", 4, 4, ()))[0], play(("bass_out", 4, 4, ()))[0]
    assert not of(drums[5], "drums") and of(drums[5], "bass")
    assert not of(bass[5], "bass") and of(bass[5], "drums")


@pytest.mark.parametrize("meter", [3, 4, 5, 7])
@pytest.mark.parametrize("kind", ideas.KINDS)
def test_every_idea_plays_in_every_meter(kind, meter):
    out, _ = play((kind, 2, 4, RIFF), meter=meter, bars=8)
    assert all(0 < e.pitch < 128 for bar in out for e in bar) and out[7]


def test_his_phrase_comes_back_changed():
    his = [(1.0, 62), (1.5, 65), (2.5, 69), (4.0, 67)]
    assert ideas.told_again(his, "as_is", 4) == ((1.0, 0), (1.5, 3), (2.5, 7), (4.0, 5))
    assert ideas.told_again(his, "upside_down", 4)[2] == (2.5, -7)
    assert len(ideas.told_again(his, "fragment", 4)) == 3
    assert ideas.told_again(his, "stretch", 4)[-1][0] == 6.0
    assert ideas.told_again(his[:1], "as_is", 4) == () and ideas.tidy([(99, 1), (-3, 2)], 4) == ()


def test_nonsense_is_no_idea():
    for bad in ((), ("dance", 0, 4, RIFF), ("riff", 0, 4, ()), ("riff", 9, 4, RIFF)):
        assert ideas.current(bad, 2, 4) is None
