"""Jam Mode follows him without falling a bar behind, and leaves the chart only when he does."""
from __future__ import annotations

from backend.analysis.changes import parse_chord_symbol
from backend.engine.chord_follower import ChordFollower, retuned
from backend.engine.harmony import harmony_of
from backend.engine.harmony_ear import HarmonyEar
from backend.engine.player_window import PlayerWindow
from backend.engine.style_reactive import BandEvent, BarContext, BarHint, ReactiveBand, Tweaks

SPB = 0.5
BAR = 4 * SPB


def chord(symbol: str):
    return parse_chord_symbol(symbol)


def voicing(symbol: str, root: bool = True) -> list[int]:
    """Left-hand root, and a few keys around the middle of the keyboard."""
    h = harmony_of(chord(symbol))
    hand = sorted({52 + (h.root + x - 52) % 12 for x in (h.third, h.seventh, 7)})
    return ([36 + h.root % 12] if root else []) + hand


def strike(ear: HarmonyEar, pitches: list[int], t: float, length: float = 0.15) -> None:
    for i, p in enumerate(pitches):
        ear.feed({"kind": "note_on", "pitch": p, "velocity": 80, "t_perf": t + 0.004 * i})
    for p in pitches:
        ear.feed({"kind": "note_off", "pitch": p, "t_perf": t + length})


def follow(played: list[str], chart: list[str], root: bool = True) -> list[str]:
    """What the band is told to play in each bar; the chart's own chord where it says nothing."""
    f, out = ChordFollower(), []
    for b in range(len(played)):
        if b:                                    # short and percussive, three times in the bar before
            for beat in (0.02, 1.5, 2.5):
                strike(f.ear, voicing(played[b - 1], root), ((b - 1) * 4 + beat) * SPB)
        c = chord(chart[b % len(chart)])
        got, _, _ = f.next_bar([c], (b * 4 - 0.9) * SPB)
        out.append(harmony_of(got or c).root)
    return out


def roots(symbols: list[str]) -> list[int]:
    return [harmony_of(chord(s)).root for s in symbols]


def test_short_percussive_chords_are_heard_after_the_keys_come_up():
    ear = HarmonyEar()
    strike(ear, voicing("F7"), 0.0)
    assert ear.read(0.8).symbol == "F7"


def test_striking_a_chord_again_does_not_forget_its_root():
    ear = HarmonyEar()
    strike(ear, voicing("Gm7"), 0.0)
    strike(ear, voicing("Gm7")[1:], 0.7)         # the right hand alone, which could be Bb as well
    assert ear.read(1.0).root_pc == 7


def test_a_melody_is_no_chord():
    ear = HarmonyEar()
    for i, p in enumerate((69, 71, 72, 74, 76, 74, 72, 71)):
        strike(ear, [p], 0.25 * i)
        assert ear.read(0.25 * i + 0.2).chord is None


def test_while_he_plays_the_chart_the_band_plays_its_next_chord_not_his_last():
    tune = ["Dm7", "G7", "Cmaj7", "A7", "Fmaj7", "Bb7", "Ebmaj7", "A7"]
    assert follow(tune * 2, tune) == roots(tune * 2)
    assert follow(tune * 2, tune, root=False) == roots(tune * 2)     # without his left hand too


def test_one_strange_bar_does_not_lose_the_tune():
    tune = ["Dm7", "G7", "Cmaj7", "A7"] * 3
    played = list(tune)
    played[5] = "Db7"
    assert follow(played, tune) == roots(tune)


def test_a_jam_is_learned_and_then_played_ahead():
    his = ["Dm7", "G7", "Cmaj7", "A7", "Fmaj7", "Bb7"]
    got = follow(his * 4, ["Dm7"])
    assert got[2 * len(his):] == roots(his * 2)  # by the third time round every change is on time


def test_he_can_come_back_to_the_chart():
    vamp = ["Dm7"]
    got = follow(["Dm7"] * 4 + ["Ab7", "Db7", "Ab7", "Db7"] + ["Dm7"] * 10, vamp)
    assert got[-4:] == [2] * 4


def test_a_bar_taken_back_leaves_nothing_behind():
    f = ChordFollower()
    strike(f.ear, voicing("G7"), 0.0)
    f.next_bar([chord("Dm7")], 1.5)
    before = (list(f._his), f._chart, f._out, f._unsure)
    undo = f.save()
    strike(f.ear, voicing("Ab7"), 2.0)
    f.next_bar([chord("Dm7")], 3.5)
    undo()
    assert (list(f._his), f._chart, f._out, f._unsure) == before


def _late_change(follow_chords: bool, he_plays: str | None) -> int:
    """The band has written a bar of Dm7. He strikes something at its start: what does beat 2 say?"""
    window = PlayerWindow(80)
    window.set_grid(0.0, 0.0, SPB)
    band = ReactiveBand(window, [BarHint()], seed=3, tweaks=Tweaks(follow_chords=follow_chords, drive=True))
    c = chord("Dm7")
    band.bar_events(BarContext(0, [c], [4], c, 4, 120, 0, 0.0))
    band.bar_events(BarContext(1, [c], [4], c, 4, 120, 1, 4.0))
    if he_plays:
        for i, p in enumerate(voicing(he_plays)):
            band.hear({"kind": "note_on", "pitch": p, "velocity": 80, "t_perf": BAR + 0.004 * i})
    return band.shape(BandEvent(0, "bass", 38, 80, 200, "bass"), 5.0).pitch % 12


def test_a_new_chord_is_answered_inside_the_bar():
    assert _late_change(True, "Bb7") == 10
    assert _late_change(True, "Dm7") == 2        # nothing new: nothing changes
    assert _late_change(True, None) == 2
    assert _late_change(False, "Bb7") == 2       # and with the switch off, never


def test_a_note_moves_as_little_as_it_can():
    was, now = harmony_of(chord("Dm7")), harmony_of(chord("Eb7"))
    assert retuned(38, was, now, bass=True) == 39      # root to root
    assert retuned(41, was, now, bass=True) == 41      # F is in Eb7 as well
    for p in range(28, 60):
        assert abs(retuned(p, was, now, bass=False) - p) <= 6 and retuned(p, was, now, False) % 12 in now.scale


def test_a_free_jam_learns_the_changes_and_keeps_them_while_he_rests():
    import backend.engine.chord_follower as cf
    f, turn = cf.ChordFollower(), ["Dm7", "G7", "Cmaj7", "Cmaj7"]
    silent = f.ear.read(0.0)
    assert f.next_free(0.0)[0] is None                           # nothing heard yet: the chart

    class Ear:
        said = None

        def read(self, t=None):
            if self.said is None:
                return silent
            chord = cf.parse_chord_symbol(self.said)
            return type("H", (), {"chord": chord, "scores": None, "symbol": self.said, "fits": lambda self, c: cf._same(chord, c)})()

    f.ear, got = Ear(), []
    for bar in range(8):
        f.ear.said = turn[bar % 4]
        got.append(f.next_free(float(bar))[0].raw)
    assert got[4:] == ["G7", "Cmaj7", "Cmaj7", "Dm7"]            # second time round it is a bar ahead of him
    f.ear.said = None                                            # he rests, and they go round without him
    assert [f.next_free(9.0 + i)[0].raw for i in range(4)] == ["G7", "Cmaj7", "Cmaj7", "Dm7"]
