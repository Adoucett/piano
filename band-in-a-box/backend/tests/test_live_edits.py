"""Changing the tune while it plays: a bar written ahead can be taken back, a
note that has sounded cannot. Runs the real clock in pretended time."""
from __future__ import annotations

import asyncio
from collections import Counter, defaultdict

import pytest

from backend.analysis.changes import parse_chord_symbol as chord
from backend.engine import band_chart
from backend.engine.genres import GENRES
from backend.engine.master_clock import MasterClock
from backend.engine.player_window import PlayerWindow
from backend.engine.style_base import StyleEvent
from backend.engine.style_reactive import BarHint, ReactiveBand, Tweaks
from backend.engine.virtual_time import run_virtual
from backend.tests.test_live_band import BLUES

# At 240 a bar is one second: the next one is written 0.225 s before the barline.
BEFORE, AFTER, LATE = 0.70, 0.80, 0.99


class Rig:
    """A clock whose notes are kept, with the moment each was sent."""

    def __init__(self, style, **options):
        self.log, self.trace, self.t0 = [], [], 0.0
        cb = {}
        for name, kind in (("piano", "piano"), ("bass", "bass"), ("drum", "drums")):
            cb[f"on_{name}_on"] = lambda p, v, k=kind: self._note("on", k, p)
            cb[f"on_{name}_off"] = lambda p, k=kind: self._note("off", k, p)
        self.clock = MasterClock(**cb, on_part_on=lambda k, p, v: self._note("on", k, p), on_part_off=lambda k, p: self._note("off", k, p),
                                 styles={"s": style}, trace=lambda k, **d: self.trace.append((k, d)), **options)

    def _note(self, what, kind, pitch):
        self.log.append((round(asyncio.get_running_loop().time() - self.t0, 3), what, kind, pitch))

    async def run(self, edits=(), **start):
        loop = asyncio.get_running_loop()
        self.t0 = loop.time()
        await self.clock.start(style="s", **start)
        for at, act in edits:
            loop.call_later(at, act, self.clock)
        await self.clock.wait()

    def ons(self, kind=None):
        return [(t, p) for t, w, k, p in self.log if w == "on" and kind in (None, k)]

    def check_balance(self):
        down = Counter()
        for _, what, kind, pitch in self.log:
            down[kind, pitch] += 1 if what == "on" else -1
            assert down[kind, pitch] in (0, 1), "struck twice, or let go twice"
        assert not +down, "left hanging"


class Pickups:
    """Every bar has a bass pickup and downbeat of its own, and counts its bars."""
    lookahead_beats = 0.9

    def __init__(self, early=-22):
        self.early, self.written, self.count = early, [], 0

    def save(self):
        was = self.count
        return lambda: setattr(self, "count", was)

    def bar_events(self, ctx):
        self.count += 1
        self.written.append((ctx.bar_idx, ctx.bpm, self.count))
        root = {"C": 40, "F": 45, "G": 47}[ctx.chords[0].root]
        return [StyleEvent(self.early, "bass", root, 80, 300), StyleEvent(500, "bass", root + 1, 80, 100)]


@pytest.mark.parametrize("at", [BEFORE, AFTER, 0.97, LATE])
def test_a_tempo_change_never_doubles_the_pickup(at):
    style = Pickups()
    rig = Rig(style)
    run_virtual(rig.run([(at, lambda c: c.set_bpm(200))], chords=[chord("C"), chord("F")], bpm=240, max_bars=3))
    assert [p for _, p in rig.ons()] == [40, 41, 45, 46, 40, 41]
    assert style.written[-1][2] == 3 and rig.clock.stats.rewritten == (at != BEFORE)     # it wrote three bars, as far as it knows
    rig.check_balance()


@pytest.mark.parametrize("at, stray", [(BEFORE, False), (AFTER, False), (LATE, True)])
def test_a_new_chart_replaces_the_pickup_or_cuts_it_off(at, stray):
    rig = Rig(Pickups())
    run_virtual(rig.run([(at, lambda c: c.set_chords(chords=[chord("G")]))], chords=[chord("C"), chord("F")], bpm=240, max_bars=2))
    played = [p for _, p in rig.ons()]
    assert played[:2] == [40, 41] and (45 in played) == stray and 47 in played
    if stray:                                    # what sounded is let go of at the barline
        assert any(w == "off" and p == 45 and abs(t - 1.0) < 0.005 for t, w, _, p in rig.log)
    rig.check_balance()


def test_a_note_that_stands_in_rings_as_long_as_the_new_bar_asks():
    rig = Rig(Pickups())
    run_virtual(rig.run([(LATE, lambda c: c.set_bpm(120))], chords=[chord("C"), chord("F")], bpm=240, max_bars=2))
    off = next(t for t, w, _, p in rig.log if w == "off" and p == 45)
    assert off == pytest.approx(1.0 + 0.278, abs=0.005)


def test_a_change_taken_back_in_time_loses_nothing():
    rig = Rig(Pickups())
    run_virtual(rig.run([(AFTER, lambda c: c.set_bpm(200)), (LATE, lambda c: c.set_bpm(240))],
                        chords=[chord("C"), chord("F")], bpm=240, max_bars=2))
    assert [p for _, p in rig.ons()] == [40, 41, 45, 46] and rig.clock.stats.rewritten == 0


def test_setting_the_same_tempo_changes_nothing():
    plain, same = Rig(Pickups()), Rig(Pickups())
    song = dict(chords=[chord("C"), chord("F")], bpm=240, max_bars=3)
    run_virtual(plain.run(**song))
    run_virtual(same.run([(AFTER, lambda c: c.set_bpm(240))], **song))
    assert plain.log == same.log


@pytest.mark.parametrize("at", [BEFORE, AFTER, LATE])
def test_a_jump_goes_where_it_should_and_each_bar_counts_once(at):
    style = Pickups()
    rig = Rig(style)
    run_virtual(rig.run([(at, lambda c: c.seek(4))], chords=[chord(x) for x in "CFCFG"], bpm=240, max_bars=6))
    assert [p for _, p in rig.ons()][-4:] == [47, 48, 40, 41] and style.count == 3
    rig.check_balance()


def test_a_jump_in_the_last_bar_is_still_made():
    rig = Rig(Pickups())
    run_virtual(rig.run([(1.5, lambda c: c.seek(0))], chords=[chord("C"), chord("F")], bpm=240, max_bars=2))
    assert [p for _, p in rig.ons()] == [40, 41, 45, 46, 40, 41, 45, 46]


def test_what_comes_next_is_known_during_a_jump():
    seen = []
    rig = Rig(Pickups())
    run_virtual(rig.run([(AFTER, lambda c: (c.seek(3), seen.append(c.next_unwritten), c.finish()))], chords=[chord("C"), chord("F")], bpm=240))
    assert seen == [3] and rig.ons()[-1][1] == 46 and len(rig.ons()) == 4


def test_planned_dropped_and_played_add_up():
    rig = Rig(Pickups())
    run_virtual(rig.run([(LATE, lambda c: c.set_bpm(200))], chords=[chord("C"), chord("F")], bpm=240, max_bars=3))
    planned = {d["id"] for k, d in rig.trace if k == "planned"}
    dropped = {d["id"]: d["why"] for k, d in rig.trace if k == "dropped"}
    assert len(planned) == 8 and len(rig.ons()) == len(planned) - len(dropped)
    assert Counter(dropped.values()) == {"cancelled": 1, "sounded already": 1}


# ----- the real band --------------------------------------------------------------

def real(genre="medium-swing", seed=5, **more):
    window = PlayerWindow(82)
    return ReactiveBand(window, [BarHint(start=i % 4 == 0) for i in range(12)], seed=seed, genre=GENRES[genre], **more), window


def close_repeats(rig, within=0.035):     # sixteenths at 240 are 62 ms, give or take; the old fault was 22
    last, out = defaultdict(lambda: -9.0), []
    for t, what, kind, pitch in rig.log:
        if what == "on":
            who = (kind, "swirl" if kind == "drums" and pitch >= 108 else pitch)
            if t - last[who] < within:
                out.append((t, who))
            last[who] = t
    return out


@pytest.mark.parametrize("genre, tweaks", [("medium-swing", {}), ("bossa", {}), ("funk", {}), ("medium-swing", {"interplay": True}), ("soul-jazz", {"interplay": True})])
def test_edits_at_any_moment_leave_no_doubles_and_nothing_hanging(genre, tweaks):
    other = band_chart.from_text("Fm7 | Bb7 | Ebmaj7 | Ebmaj7").bars
    for k in range(24):
        band, window = real(genre, tweaks=Tweaks(**tweaks))
        rig = Rig(band, player=window)
        at = 2.0 + k / 24
        edits = [(at, lambda c: c.set_bpm(220)), (at + 1.01, lambda c: c.set_chords(bars=other)), (at + 1.02, lambda c: c.seek(2)), (at + 2.3, lambda c: c.seek(0)),
                 (at + 2.31, lambda c: c.set_bpm(250)), (at + 2.9, lambda c: c.finish())]
        run_virtual(rig.run(edits, bars=BLUES.bars, bpm=240))
        assert len(rig.ons()) > 40
        assert not close_repeats(rig), (k, close_repeats(rig))
        rig.check_balance()


def snapshot(band):
    return ([(m.slot, m.rng.getstate(), m._dice.getstate(), m.mood, list(m.memory), {k: repr(v) for k, v in vars(m.player).items() if k != "rng"}) for m in band.musicians],
            band._rng.getstate(), {k: repr(getattr(band, k)) for k in band._WRITTEN})


@pytest.mark.parametrize("genre", ["medium-swing", "bossa", "funk", "jazz-waltz"])
def test_the_band_forgets_a_bar_completely(genre):
    from backend.tests.test_same_notes import _context
    band, window = real(genre)
    window.set_grid(0, 0, 0.4)
    bpb = GENRES[genre].meter or 4
    for i in range(7):
        band.bar_events(_context(BLUES, i, bpb, 150, i * bpb))
    before, undo = snapshot(band), band.save()
    first = band.bar_events(_context(BLUES, 7, bpb, 150, 7 * bpb))
    undo()
    assert snapshot(band) == before
    assert band.bar_events(_context(BLUES, 7, bpb, 150, 7 * bpb)) == first


def test_what_really_sounded_is_remembered_through_a_rollback():
    from backend.tests.test_same_notes import _context
    band, window = real()
    window.set_grid(0, 0, 0.4)
    band.bar_events(_context(BLUES, 0, 4, 150, 0))
    undo = band.save()
    band.bar_events(_context(BLUES, 1, 4, 150, 4))
    band._last_kick, band._last_react, band._last_answer, band._answer_id = 3.9, 3.8, 3.5, 7
    undo()
    assert (band._last_kick, band._last_react, band._last_answer, band._answer_id) == (3.9, 3.8, 3.5, 7)


def test_a_new_style_in_the_middle_keeps_the_new_players():
    band, window = real()
    rig = Rig(band, player=window)
    chart = band_chart.from_text("C6 | F7").bars

    def change(clock):
        band.set_genre(GENRES["bossa"])
        clock.set_chords(bars=chart)
    run_virtual(rig.run([(2.85, change), (5.5, lambda c: c.finish())], bars=BLUES.bars, bpm=240))
    assert band.genre is GENRES["bossa"] and type(band._bassist).__name__ == "GrooveBassist"
    rig.check_balance()


# ----- on time, too -----------------------------------------------------------------

@pytest.mark.parametrize("at", [BEFORE, 0.9])
def test_the_first_bar_after_a_change_is_written_ahead_with_its_pickup(at):
    """It used to be written at the barline, so its first notes were always late."""
    rig = Rig(Pickups())
    run_virtual(rig.run([(at, lambda c: c.set_chords(chords=[chord("G")]))], chords=[chord("C"), chord("F")], bpm=240, max_bars=2))
    # The only event after 0.9 that lets the clock look again is the pickup itself.
    when = next(t for t, p in rig.ons() if p == 47)
    assert when == pytest.approx(0.978 if at == BEFORE else 1.0, abs=0.003)


@pytest.mark.parametrize("genre", ["medium-swing", "bossa", "funk"])
def test_after_most_changes_nothing_is_late(genre):
    late = []
    for k in range(24):
        band, window = real(genre)
        rig = Rig(band, player=window)
        run_virtual(rig.run([(3.0 + k / 24, lambda c: c.set_bpm(200)), (6.0, lambda c: c.finish())], bars=BLUES.bars, bpm=240, count_in_bars=1))
        late.append(max(rig.clock.stats.late_ms))
        rig.check_balance()
    assert sum(x > 1 for x in late) <= 4, late


def test_two_changes_after_the_pickup_still_make_one_pickup():
    rig = Rig(Pickups())
    run_virtual(rig.run([(0.985, lambda c: c.set_bpm(200)), (0.99, lambda c: c.set_bpm(180)), (0.995, lambda c: c.set_bpm(210))],
                        chords=[chord("C"), chord("F")], bpm=240, max_bars=2))
    assert [p for _, p in rig.ons()] == [40, 41, 45, 46]
    rig.check_balance()
