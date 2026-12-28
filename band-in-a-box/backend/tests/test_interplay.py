"""Do the musicians play to each other when asked, and only then?

    python -m backend.tests.test_interplay       # the measurements, off against on
"""
from __future__ import annotations

from collections import Counter
from statistics import mean

import pytest

from backend.engine.band_chart import Chart, _bars
from backend.engine.drummer import KICK, Stroke
from backend.engine.genres import GENRES
from backend.engine.interplay import bass_after, kick_after
from backend.engine.player_window import PlayerWindow
from backend.engine.style_reactive import BarHint, ReactiveBand, Tweaks
from backend.tests.test_live_band import rehearse

FORM = "Dm7 | G7 | Cmaj7 | A7b9 | Dm7 G7 | Em7 A7 | Fm7 Bb7 | Cmaj7"


def chart_for(g):
    bars = _bars(FORM, "x")
    return Chart("x", bars, [BarHint(start=i % 8 == 0) for i in range(8)], None, g.meter or 4)


def playing(bars, bpb, low=60, high=79):
    """Two hands in the middle of the piano: (beat, velocity, pitch, length)."""
    spots = (0, 1.6, 2, 3.6) if bpb == 4 else (0, 1.6, 2)
    return [(b * bpb + s + 0.004 * i, 84, p, 0.4) for b in range(bars) for s in spots for i, p in enumerate((low, low + 5, high))]


def perform(genre, on, bars=48, seed=1, **more):
    g, tw = GENRES[genre], Tweaks(interplay=on, fills=1.5, **more)
    c = chart_for(g)
    return rehearse(playing(bars, g.meter or 4), bars, c, c.hints, bpb=g.meter or 4, bpm=g.bpm, genre=g, tweaks=tw, seed=seed)


def measure(result, bpm, bpb):
    """What a listener would notice, from the notes that sounded."""
    q, out = 60000 / bpm, Counter()
    for (st, evs), (_, following) in zip(result[4:], result[5:]):
        ons = [(e.t_offset_ms / q, e) for e in evs]
        fill = min((b for b, e in ons if e.layer == "fill"), default=None)
        if fill is not None:
            out["fills"] += 1
            out["over_fill"] += sum(b > fill - 0.05 and e.channel_kind not in ("bass", "drums", "perc") for b, e in ons)
            out["ghosts_in_fill"] += sum(b > fill - 0.05 and e.channel_kind == "bass" and e.layer == "ghost" for b, e in ons)
        kicks = [b for b, e in ons if e.channel_kind == "drums" and e.pitch == KICK]
        if fill is None and not st.solo:
            for b, e in ons:
                if e.channel_kind == "bass" and e.layer == "bass" and 0.2 < b % 1 < 0.9 and e.duration_ms / q >= 0.25:     # not a staccato riff
                    out["pushes"] += 1
                    out["met"] += any(abs(b - k) < 0.12 for k in kicks)
        chords = [(b, e) for b, e in ons if e.channel_kind not in ("bass", "drums", "perc")]
        out["chord_notes"] += len(chords)
        out["doubled"] += sum(any(a.channel_kind != e.channel_kind and a.pitch == e.pitch and abs(b - x) < 0.15 for x, a in chords) for b, e in chords)
        out["in_his_hands"] += sum(60 <= e.pitch <= 79 for _, e in chords)
        out["notes"] += len(ons)
    return out


def test_off_is_the_default_and_calls_nothing(monkeypatch):
    from backend.engine import interplay
    for name in ("bass_after", "kick_after", "comp_after", "place", "leads", "shifted"):
        monkeypatch.setattr(interplay, name, lambda *a, **k: pytest.fail("interplay is off"))
    assert Tweaks().interplay is False
    perform("medium-swing", False, bars=16)
    perform("funk", False, bars=16)


def both(genre):
    g = GENRES[genre]
    return [measure(perform(genre, on), g.bpm, g.meter or 4) for on in (False, True)]


@pytest.mark.parametrize("genre", sorted(GENRES))
def test_every_style_gets_clearer_and_nobody_stops_playing(genre):
    off, on = both(genre)
    assert on["ghosts_in_fill"] == 0
    assert on["over_fill"] <= off["over_fill"]
    assert on["doubled"] <= off["doubled"]
    assert on["in_his_hands"] / on["chord_notes"] <= off["in_his_hands"] / off["chord_notes"] + 0.11
    if off["pushes"] and on["pushes"]:
        assert on["met"] / on["pushes"] >= off["met"] / off["pushes"] - 0.03
    assert on["notes"] >= 0.6 * off["notes"]
    assert on["chord_notes"] >= 0.35 * off["chord_notes"]


def test_the_kick_meets_the_bass_and_a_written_groove_stays():
    from types import SimpleNamespace as N
    bass = [(0, 1, 36, 3), (1.5, 0.5, 38, 2), (3.5, 0.8, 40, 4)]
    stage = N(plan=N(drums="ride", solo=None), played={"bass": bass, "drums": []}, before={})
    strokes = [Stroke(0, KICK, 40, "kick"), Stroke(3.0, KICK, 40, "comp"), Stroke(2, 51, 60, "time")]
    out = kick_after(strokes, stage, 0.5, written=False)
    assert {s.beat for s in out if s.key == KICK} == {0, 1.5, 3.5}
    one = kick_after(strokes, stage, 0.5, written=True)
    assert sum(s.key == KICK for s in one) == 2 and Stroke(0, KICK, 40, "kick") in one


def test_the_bass_keeps_the_beat_through_a_fill_and_lands_after_it():
    from types import SimpleNamespace as N
    fill = [Stroke(2.5, 38, 60, "fill"), Stroke(3.5, 38, 60, "fill")]
    notes = [(0, 1, 36, 3), (1, 1, 38, 0), (2, 1, 40, 0), (2.66, 0.2, 40, -12), (3, 1, 41, 0)]
    assert [n[0] for n in bass_after(notes, N(played={"drums": fill}, before={}))] == [0, 1, 2, 3]
    assert bass_after(notes, N(played={}, before={"drums": fill}))[0][3] == 8


def test_a_muted_player_is_not_followed():
    g = GENRES["medium-swing"]
    c = chart_for(g)
    band = ReactiveBand(PlayerWindow(82), c.hints, seed=1, genre=g, tweaks=Tweaks(interplay=True, drive=True), present=lambda s: s != "drums")
    from backend.tests.test_same_notes import _context
    for i in range(16):
        band.bar_events(_context(c, i, 4, 140, i * 4.0))
        assert "drums" not in band._lately


def test_the_same_seed_gives_the_same_interplay_and_a_bar_can_be_taken_back():
    from backend.tests.test_same_notes import _context
    assert perform("bossa", True) == perform("bossa", True)
    g = GENRES["soul-jazz"]
    c, window = chart_for(g), PlayerWindow(82)
    window.set_grid(0, 0, 0.4)
    for beat, vel, pitch, _ in playing(20, 4):
        window.add(beat, vel, pitch)
    band = ReactiveBand(window, c.hints, seed=2, genre=g, tweaks=Tweaks(interplay=True))
    for i in range(12):
        undo = band.save()
        first = band.bar_events(_context(c, i, 4, g.bpm, i * 4.0))
        undo()
        assert band.bar_events(_context(c, i, 4, g.bpm, i * 4.0)) == first


def _comping(density, silence=0.0, loudness=80.0, beats=(0.0, 1.0, 2.0, 3.0)):
    import random
    from types import SimpleNamespace as N
    from backend.engine.interplay import space
    stage = N(feel=N(loudness=loudness, density=density, silence=silence), plan=N(his_spots=frozenset({0.0, 2.0})), ctx=N(beats_per_bar=4))
    return sorted(set(beats) - space(list(beats), stage, N(_dice=random.Random(1))))


def test_the_rhythm_guitar_makes_room_for_a_busy_pianist():
    assert _comping(2) == [0, 1, 2, 3]                       # he says little: four to the bar
    assert _comping(6) == [1, 3]                             # he is playing: two and four
    assert _comping(10) == []                                # he is everywhere: leave it to him
    assert _comping(10, silence=2) == _comping(10, loudness=None) == [0, 1, 2, 3]      # he rests: the floor is theirs
    assert _comping(7, beats=(0.5, 1.5, 2.0)) and len(_comping(7, beats=(0.5, 1.5, 2.0))) < 3


def test_a_chord_note_does_not_grind_against_a_key_he_holds():
    from backend.engine.interplay import rubs
    assert rubs(61, (60,)) and rubs(59, (60,)) and rubs(73, (60,))
    assert not rubs(60, (60,)) and not rubs(71, (60,)) and not rubs(61, ())      # a major seventh is a colour


if __name__ == "__main__":
    rows = [both(g) for g in sorted(GENRES)]
    print(f"{'style':14s} {'over fill':>13s} {'kick meets bass':>17s} {'doubled notes':>15s} {'in his range':>14s} {'all notes':>13s}")
    share = lambda c, a, b: 100 * c[a] / c[b] if c[b] else 0.0
    for g, (off, on) in zip(sorted(GENRES), rows):
        per = lambda c: c["over_fill"] / max(1, c["fills"])
        print(f"{g:14s} {per(off):5.1f} → {per(on):4.1f}  {share(off, 'met', 'pushes'):6.0f}% → {share(on, 'met', 'pushes'):3.0f}%  {share(off, 'doubled', 'chord_notes'):6.0f}% → {share(on, 'doubled', 'chord_notes'):2.0f}%"
              f"  {share(off, 'in_his_hands', 'chord_notes'):5.0f}% → {share(on, 'in_his_hands', 'chord_notes'):2.0f}%  {off['notes']:5d} → {on['notes']:4d}")
    a, b = (sum((r[i] for r in rows), Counter()) for i in (0, 1))
    print("together: kick meets bass", round(share(a, "met", "pushes")), "→", round(share(b, "met", "pushes")), "%; doubled", round(share(a, "doubled", "chord_notes"), 1), "→",
          round(share(b, "doubled", "chord_notes"), 1), "%; chord notes in his range", round(share(a, "in_his_hands", "chord_notes")), "→", round(share(b, "in_his_hands", "chord_notes")),
          "%; notes per bar", round(a["notes"] / 32 / 43, 1), "→", round(b["notes"] / 32 / 43, 1), "; kick per style mean", round(mean(share(r[1], "met", "pushes") for r in rows)))
