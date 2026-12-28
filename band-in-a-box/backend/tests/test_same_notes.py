"""A fingerprint of everything the band plays, so a refactor can prove it changed
nothing you can hear.

It was taken when all the musicians rolled one set of dice. Now each has its own, so
the test hands them the old shared set (:func:`one_set_of_dice`): with that and no
personalities, every note must still be the same. Whatever else changes in the music
comes from a personality, a mute, or the dice.

For a set of fixed-seed scenarios it records one line per bar: the bar's plan and
every note, sorted. The saved fingerprint in ``same_notes.json`` was taken from the
code before the "independent musicians" change. If a bar differs, the test names it.

Re-record only on purpose, when the music is meant to change::

    SAME_NOTES_RECORD=1 .venv/bin/python -m pytest -q backend/tests/test_same_notes.py

Time the writing of a bar (before and after a change), to show it did not get slower::

    SAME_NOTES_TIME=1 .venv/bin/python -m pytest -q backend/tests/test_same_notes.py -s -k timing
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import time
from pathlib import Path

import pytest

from backend.engine import band_chart
from backend.engine.genres import GENRES
from backend.engine.player_window import PlayerWindow
from backend.engine.style_reactive import BarContext, BarHint, ReactiveBand, Tweaks
from backend.live_band import DEFAULT_CHART, DEFAULT_TAKE
from backend.midi.simulated_player import load_take
from backend.tests.test_live_band import BLUES, comping, rehearse

HERE = Path(__file__).resolve().parent
RECORD = HERE / "same_notes.json"


# ----- how a bar is written down -------------------------------------------

def _state(st) -> list:
    """The plan for a bar, as the tests and the page see it."""
    return [st.bar_idx, st.bass, st.drums, st.fill, round(st.fill_length, 3),
            round(st.heat, 4), round(st.busy, 4), round(st.swing, 4), st.driving,
            st.section_start, st.chorus_start, st.phrase_end, st.since_start,
            round(st.low_hand, 3), bool(st.solo), st.ending, list(st.hits)]


def _event(e) -> list:
    return [e.channel_kind, e.pitch, e.velocity, e.t_offset_ms, e.duration_ms, getattr(e, "layer", "")]


def _hash(obj) -> str:
    """A short, stable fingerprint of one bar. Hashed to keep the saved file small;
    a mismatch still names the scenario and bar, and the current bar is printed."""
    return hashlib.sha1(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:16]


def _bars(result) -> list:
    """``[(state, events)]`` from :func:`rehearse` -> ``[(hash, detail)]`` per bar.
    Only the hash is saved; the detail makes a failure readable."""
    out = []
    for st, evs in result:
        d = [_state(st), sorted(_event(e) for e in evs)]
        out.append((_hash(d), d))
    return out


# ----- the harder scenarios: a style change and a jump back ----------------

def _split(chords, bpb):
    return [bpb] if len(chords) == 1 else [bpb - bpb // 2, bpb // 2]


def _context(chart, x, bpb, bpm, start_beat, last=False):
    """The bar the clock would ask for, exactly as :func:`rehearse` builds it."""
    chords, *ahead = (chart.bars[(x + k) % chart.length] for k in range(3))
    return BarContext(x, chords, _split(chords, bpb), ahead[0][0], bpb, bpm, x % chart.length,
                      start_beat, [(c, _split(c, bpb)) for c in ahead], last)


def _written(plan, *, bpb=4, bpm=140, seed=1, genres=None):
    """Write the bars named in ``plan`` = [(bar_idx, genre_id or None)], letting the
    index jump backwards the way :meth:`MasterClock.seek` makes it. The player keeps
    a steady comp, preloaded, so the reading at each barline is settled."""
    window = PlayerWindow(82)
    window.set_grid(0.0, 0.0, 60 / bpm)
    for beat, vel in comping(40):
        window.add(beat, vel)
    first = genres[0] if genres else None
    band = ReactiveBand(window, BLUES.hints, seed=seed, genre=GENRES[first] if first else None)
    out, start = [], 0.0
    for bar_idx, genre_id in plan:
        if genre_id is not None:
            band.set_genre(GENRES[genre_id])
        evs = band.bar_events(_context(BLUES, bar_idx, bpb, bpm, start))
        d = [bar_idx, genre_id, sorted(_event(e) for e in evs)]
        out.append((_hash(d), d))
        start += bpb                            # wall-clock always moves on, even on a jump back
    return out


# ----- every scenario ------------------------------------------------------

def scenarios() -> dict:
    """``{name: [(hash, detail)]}`` for every fixed-seed scenario."""
    out: dict[str, list] = {}

    # Each of the 32 styles, driving itself, on an eight-bar ii-V form.
    form = band_chart.Chart("x", band_chart._bars("Dm7 | G7 | Cmaj7 | A7b9 | Dm7 G7 | Em7 A7 | Fm7 Bb7 | Cmaj7", "x"),
                             [BarHint(start=i % 8 == 0) for i in range(8)], None, 4)
    for name in sorted(GENRES):
        g = GENRES[name]
        meter = g.meter or 4
        chart = band_chart.Chart("x", form.bars, form.hints, None, meter)
        out[f"style:{name}"] = _bars(rehearse([], 24, chart, chart.hints, bpb=meter, bpm=g.bpm,
                                               genre=g, tweaks=Tweaks(drive=True, energy=0.3)))

    # The real recorded take on its own chart.
    take = [(a, v) for a, _, _, v in load_take(DEFAULT_TAKE, 3840)]
    chart = band_chart.from_song_json(DEFAULT_CHART)
    out["take"] = _bars(rehearse(take, chart.length, chart, chart.hints))

    # A plain comp, the house trio, so bass and drums are fully exercised.
    out["comp"] = _bars(rehearse(comping(24)))

    # Three-four.
    out["waltz"] = _bars(rehearse([(b, 80) for b in range(40)], 12, bpb=3))

    # Trading fours with the drummer.
    out["trade"] = _bars(rehearse(comping(24), tweaks=Tweaks(trade=4)))

    # An ending.
    out["ending"] = _bars(rehearse(comping(8), 8, last=True))

    # A gap that invites an answer, then he comes back in.
    gap = [n for n in comping(6) if not 17 < n[0] < 20]
    out["gap"] = _bars(rehearse(gap, 6))

    # A style change part-way through, and a jump back over the barline.
    out["change"] = _written([(i, None) for i in range(4)] + [(i, "bossa") for i in range(4, 8)]
                             + [(i, "funk") for i in range(8, 12)])
    out["jump_back"] = _written([(i, None) for i in range(10)] + [(i, None) for i in range(4, 8)])

    return out


# ----- the test ------------------------------------------------------------

@pytest.fixture
def one_set_of_dice(monkeypatch):
    """The band as it was before its musicians were independent."""
    hire = ReactiveBand._hire

    def dice(band, slot):
        return band._rng if slot in ("bass", "drums") else random.Random(band._rng.random())

    def hired(band):
        hire(band)
        for m in band.musicians:
            m.rng = band._rng

    monkeypatch.setattr(ReactiveBand, "_dice", dice)
    monkeypatch.setattr(ReactiveBand, "_hire", hired)


def test_the_band_plays_the_same_notes_as_before(one_set_of_dice):
    got = scenarios()
    hashes = {name: [h for h, _ in bars] for name, bars in got.items()}
    if os.environ.get("SAME_NOTES_RECORD") == "1" or not RECORD.exists():
        RECORD.write_text(json.dumps(hashes, indent=0))
        pytest.skip(f"recorded {sum(len(v) for v in hashes.values())} bars to {RECORD.name}")
    want = json.loads(RECORD.read_text())
    assert set(hashes) == set(want), "scenarios changed; re-record on purpose"
    for name in want:
        g, w = got[name], want[name]
        assert len(g) == len(w), f"{name}: {len(g)} bars, was {len(w)}"
        for i, ((h, detail), b) in enumerate(zip(g, w)):
            assert h == b, f"{name}, bar {i} differs from the recording.\n now: {detail}"


@pytest.mark.skipif(os.environ.get("SAME_NOTES_TIME") != "1", reason="timing is opt-in")
def test_timing_of_writing_a_bar(capsys):
    """How long :meth:`bar_events` takes, to compare before and after a change."""
    window = PlayerWindow(82)
    window.set_grid(0.0, 0.0, 60 / 140)
    for beat, vel in comping(200):
        window.add(beat, vel)
    band = ReactiveBand(window, BLUES.hints, seed=1)
    reps, per = 4000, []
    for x in range(reps):
        t = time.perf_counter()
        band.bar_events(_context(BLUES, x, 4, 140, float(x * 4)))
        per.append((time.perf_counter() - t) * 1000)
    per.sort()
    with capsys.disabled():
        print(f"\nbar_events over {reps} bars: median {per[reps // 2]:.3f} ms, "
              f"p99 {per[int(0.99 * reps)]:.3f} ms, worst {per[-1]:.3f} ms")
