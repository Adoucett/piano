"""Jam Mode: the ear hears the chord, and the band plays it when following."""
from __future__ import annotations

from collections import Counter

from backend.analysis.changes import parse_chord_symbol
from backend.engine.harmony import harmony_of
from backend.engine.harmony_ear import HarmonyEar
from backend.engine.player_window import PlayerWindow
from backend.engine.style_reactive import BarContext, BarHint, ReactiveBand, Tweaks


def _play(ear: HarmonyEar, pitches: list[int], t0: float = 0.0) -> None:
    for i, p in enumerate(pitches):
        ear.feed({"kind": "note_on", "pitch": p, "velocity": 80, "t_perf": t0 + 0.01 * i})


def test_the_ear_hears_a_chord_and_says_when_it_cannot():
    ear = HarmonyEar()
    assert ear.read().chord is None                         # silence
    ear.feed({"kind": "note_on", "pitch": 60, "velocity": 80, "t_perf": 0.0})
    assert ear.read().chord is None                         # one note is not a chord
    _play(ear, [60, 64, 67, 71])                            # C E G B -> C major
    g = ear.read()
    assert g.chord is not None and g.symbol == "C" and g.confidence >= 0.55
    ear.reset()
    _play(ear, [50, 62, 65, 69])                            # D F A, rooted -> minor (the 7 classes fold m7 into m)
    assert ear.read().symbol == "Dm"
    ear.reset()
    _play(ear, [53, 57, 60, 63])                            # F A C Eb -> dominant
    assert ear.read().symbol == "F7"


def test_a_pedalled_chord_is_still_heard_after_the_keys_are_let_go():
    ear = HarmonyEar()
    ear.feed({"kind": "sustain", "pressed": True, "t_perf": 0.0})
    _play(ear, [55, 58, 62, 65], t0=0.1)                    # G Bb D F -> G minor
    for p in (55, 58, 62, 65):
        ear.feed({"kind": "note_off", "pitch": p, "t_perf": 0.3})
    assert ear.read(0.4).symbol == "Gm"                     # the pedal holds it
    ear.feed({"kind": "sustain", "pressed": False, "t_perf": 5.0})
    assert ear.read(6.0).chord is None                      # long gone and faded


def _bass_pcs(follow: bool, chart: str, played: list[int] | None) -> Counter:
    window = PlayerWindow(80)
    window.set_grid(0.0, 0.0, 0.5)
    band = ReactiveBand(window, [BarHint()], seed=3, tweaks=Tweaks(follow_chords=follow, drive=True))
    if played:
        _play(band._ear, played)
    chord = parse_chord_symbol(chart)
    ctx = BarContext(0, [chord], [4], chord, 4, 120, 0, 0.0)
    events = band.bar_events(ctx)
    return Counter(e.pitch % 12 for e in events if e.channel_kind == "bass")


def test_the_band_follows_the_chord_it_hears_only_when_following():
    heard = parse_chord_symbol("F7")
    # Following: the chart says C, but he is playing F7, so the bass plays F.
    on = _bass_pcs(follow=True, chart="Cmaj7", played=[53, 57, 60, 63])
    assert harmony_of(heard).bass in on and len(on) > 0
    # Not following: the same playing is ignored and the bass keeps to the chart (C).
    off = _bass_pcs(follow=False, chart="Cmaj7", played=[53, 57, 60, 63])
    assert harmony_of(parse_chord_symbol("Cmaj7")).bass in off
    assert on != off


def test_following_but_unsure_keeps_to_the_chart():
    # One note is not enough to be sure, so the bass stays on the written C.
    unsure = _bass_pcs(follow=True, chart="Cmaj7", played=[60])
    chart = _bass_pcs(follow=False, chart="Cmaj7", played=None)
    assert unsure == chart
