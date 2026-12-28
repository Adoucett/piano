"""What counts as sounding: keys down, notes under the pedal, and lost note-offs."""
from __future__ import annotations

import pytest

from backend.engine.player_window import RING_S, PlayerWindow
from backend.engine.style_reactive import BarHint
from backend.tests.test_live_band import comping, rehearse

SPB = 0.5


def window():
    w = PlayerWindow()
    w.set_grid(100.0, 0.0, SPB)
    return w


def feed(w, beat, kind, **more):
    w.feed({"kind": kind, "t_perf": 100 + beat * SPB, **more})


def on(w, beat, pitch=60, velocity=80):
    feed(w, beat, "note_on", pitch=pitch, velocity=velocity)


def off(w, beat, pitch=60):
    feed(w, beat, "note_off", pitch=pitch)


def pedal(w, beat, down):
    feed(w, beat, "sustain", pressed=down)


def test_a_held_key_is_never_silence():
    w = window()
    on(w, 0)
    assert [w.silence(b) for b in (1, 4.1, 8, 40)] == [0, 0, 0, 0] and w.keys_held == (60,)
    off(w, 41)
    assert w.silence(43) == 2


def test_the_pedal_keeps_notes_until_it_lifts():
    w = window()
    pedal(w, 0, True); on(w, 0); off(w, 0.5)
    assert w.silence(9) == 0 and w.pedal_held == (60,) and not w.keys_held
    pedal(w, 10, False)
    assert w.silence(12) == 2


def test_a_pedal_held_for_good_dies_away():
    w = window()
    pedal(w, 0, True); on(w, 0); off(w, 0.5)
    end = RING_S / SPB
    assert w.silence(end - 0.1) == 0 and w.silence(end + 1) == pytest.approx(1)


def test_a_pedal_with_nothing_under_it_is_silence():
    w = window()
    on(w, 0); off(w, 1); pedal(w, 2, True)
    assert w.silence(4) == 3


def test_a_key_struck_again_under_the_pedal():
    w = window()
    pedal(w, 0, True); on(w, 0); off(w, 1); on(w, 2)
    pedal(w, 3, False)
    assert w.keys_held == (60,) and not w.pedal_held and w.silence(9) == 0
    off(w, 10)
    assert w.silence(11) == 1


def test_velocity_zero_is_a_note_off():
    w = window()
    on(w, 0); on(w, 1, velocity=0)
    assert not w.keys_held and w.silence(3) == 2 and w.last_attack(3).beat == 0


def test_a_note_off_after_another_key_went_down():
    w = window()
    on(w, 0, 60); on(w, 1, 64); off(w, 1.2, 60)
    assert w.silence(8) == 0
    off(w, 9, 64)
    assert w.silence(10) == 1


def test_unplugging_lets_go_of_everything():
    w = window()
    pedal(w, 0, True); on(w, 0, 60); on(w, 0, 64); off(w, 1, 64)
    feed(w, 6, "gone")
    assert not w.keys_held and not w.pedal_held and w.silence(8) == 2
    on(w, 9); off(w, 10)
    assert w.silence(11) == 1                    # and the pedal is not still down


def test_what_was_down_before_the_band_came_in():
    w = PlayerWindow()
    w.feed({"kind": "note_on", "t_perf": 99.0, "pitch": 48, "velocity": 70})    # no grid yet: no crash
    w.reset()
    w.set_grid(100.0, 0.0, SPB)
    feed(w, 0, "state", keys={48: 99.0}, pedal=True)
    assert w.silence(7) == 0
    off(w, 8, 48)
    assert w.pedal_held == (48,) and w.silence(9) == 0


def test_fast_notes_are_separate_and_a_rolled_chord_is_not():
    w = PlayerWindow()
    w.set_grid(0.0, 0.0, 0.3)                    # 200 to the minute, sixteenths: 75 ms apart
    for i in range(8):
        w.add(i / 4, 80, 60 + i)
    assert len(w.attacks_between(0, 3)) == 8
    for i in range(5):                           # 30 ms apart, but longer than one hand rolls
        w.add(4 + i * 0.1, 80, 60 + i)
    assert [a.size for a in w.attacks_between(3.9, 5)] == [3, 2] or [a.size for a in w.attacks_between(3.9, 5)] == [4, 1]


@pytest.mark.parametrize("length", [7.9, 11.9])
def test_the_drummer_does_not_talk_over_a_long_chord(length):
    warm = comping(4)
    held = [(16.0, 80, 60 + 4 * i, length) for i in range(3)]
    phrase = [(b, 80, 60, 0.3) for b in (13.0, 13.6, 14.6)]
    r = rehearse(warm[:-6] + phrase + held, 8, hints=[BarHint(drums="brushes")])
    said = [i * 4 + e.t_offset_ms * 140 / 60000 for i, (_, evs) in enumerate(r) for e in evs if e.layer.startswith("answer")]
    assert not [b for b in said if 16 < b < 16 + length]
