"""A memory of the pianist's rhythmic ideas, and the band locking in with one."""
from __future__ import annotations

from backend.analysis.changes import parse_chord_symbol
from backend.engine.motifs import MotifMemory
from backend.engine.player_window import PlayerWindow
from backend.engine.style_reactive import BarContext, BarHint, ReactiveBand, Tweaks

FIG = (0.0, 1.0, 1.5, 2.5)
LINE = (60, 62, 64, 62)


def test_memory_brings_back_a_figure_heard_before():
    m = MotifMemory(cooldown=2)
    m.observe(0, FIG, LINE)
    assert m.recall(1) is None                       # heard only once
    m.observe(2, FIG, LINE)
    r = m.recall(5)                                  # twice, and gone a few bars: bring it back
    assert r is not None and r.onsets == FIG and r.times == 2 and r.contour == (2, 2, -2)
    assert m.recall(6) is None                       # not again right away (cooldown)


def test_a_scrap_is_not_a_figure():
    m = MotifMemory()
    m.observe(0, (0.0, 1.0), (60, 62))
    m.observe(2, (0.0, 1.0), (60, 62))
    assert m.recall(4) is None                       # too few notes to count as an idea


def test_save_puts_the_memory_back():
    m = MotifMemory()
    m.observe(0, FIG, LINE)
    undo = m.save()
    m.observe(1, FIG, LINE)
    m.observe(2, (0.0, 0.5, 1.0, 2.0), (60, 61, 62, 64))
    undo()
    assert m._seen == {FIG: [1, 0, (2, 2, -2)]}       # the later bars never happened


def _run(motifs: bool, figure_bars: set[int], bars: int = 10):
    window = PlayerWindow(80)
    window.set_grid(0.0, 0.0, 0.5)
    for b in figure_bars:                            # play the figure in these bars
        for beat, pitch in zip(FIG, LINE):
            window.add(b * 4 + beat, 90, pitch)
    band = ReactiveBand(window, [BarHint()], seed=2, tweaks=Tweaks(motifs=motifs, drive=True))
    c = parse_chord_symbol("Dm7")
    intents, events = [], []
    for b in range(1, bars):
        ctx = BarContext(b, [c], [4], c, 4, 120, 0, float(b * 4))
        evs = band.bar_events(ctx)
        intents.append(band._intents[b])
        events.append(tuple((e.channel_kind, e.pitch, e.t_offset_ms) for e in evs))
    return intents, events


def test_the_band_locks_in_with_a_returning_figure():
    intents, _ = _run(motifs=True, figure_bars={0, 1, 6, 7})
    recalled = [it for it in intents if it.motif]
    assert recalled, "a repeated figure should have been brought back"
    it = recalled[0]
    assert set(FIG) <= set(it.hits)                  # the band locks onto the figure's beats


def test_without_a_repeat_the_memory_changes_nothing():
    on = _run(motifs=True, figure_bars={2})          # played once, never returns
    off = _run(motifs=False, figure_bars={2})
    assert all(not it.motif for it in on[0])
    assert on[1] == off[1]                            # exactly the same notes as with it switched off
