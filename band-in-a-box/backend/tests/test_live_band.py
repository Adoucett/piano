"""The live band: does it react, does it keep time, does it ever leave a note on?"""
from __future__ import annotations

import asyncio
import heapq
import itertools
import re
from collections import Counter
from dataclasses import replace
from pathlib import Path
from statistics import mean

import pytest

from backend.engine import band_chart, band_output
from backend.engine.band_output import BandOutput
from backend.engine.harmony import harmony_of
from backend.engine.master_clock import MasterClock
from backend.engine.player_window import PlayerWindow
from backend.engine.style_base import StyleEvent
from backend.engine.style_reactive import KIT, BarContext, BarHint, ReactiveBand
from backend import live_band
from backend.live_band import DEFAULT_CHART, DEFAULT_TAKE, parse_args, play
from backend.midi import ports
from backend.midi.output_router import MidiOutputRouter
from backend.midi.simulated_player import SimulatedPlayer, load_take

ROOT = Path(__file__).resolve().parents[2]
BPM = 140
Q = 60_000 / BPM
BLUES = band_chart.from_text("A7 | D7 | A7 | A7 | D7 | D7 | A7 | F#7b9 | Bm7 | E7 | A7 F#7 | Bm7 E7")


# ----- helpers -------------------------------------------------------------

def rehearse(notes, bars=24, chart=BLUES, hints=None, seed=1, bpb=4, bpm=BPM, last=False, touch=82,
             genre=None, tweaks=None):
    """Play ``notes`` [(beat, velocity)] or [(beat, velocity, pitch, length)] to the
    band the way the clock does, without waiting for real time: bars written ahead,
    checkpoints in every beat, each note shaped as it sounds, accents caught.
    Returns [(state, events that sounded)], one per bar."""
    q, window, states = 60_000 / bpm, PlayerWindow(touch), []
    window.set_grid(0.0, 0.0, 60 / bpm)
    band = ReactiveBand(window, hints or [BarHint()], seed=seed, on_bar=states.append, genre=genre, tweaks=tweaks)
    count, todo, out = itertools.count(), [], [[] for _ in range(bars)]
    push = lambda beat, order, what, x: heapq.heappush(todo, (beat, order, next(count), what, x))

    def sound(ev, beat):
        bar = min(bars - 1, max(0, int((beat + 0.1) // bpb)))
        out[bar].append(replace(ev, t_offset_ms=round((beat - bar * bpb) * q)))

    for n in notes:
        push(n[0], 0, "on", n)
        if len(n) > 3:
            push(n[0] + n[3], 0, "off", n)
    for bar in range(bars):
        push(bar * bpb - band.lookahead_beats, 1, "write", bar)
        for b in range(bpb):
            for c in band.checkpoint_beats:
                push(bar * bpb + b + c, 1, "check", None)
    split = lambda chords: [bpb] if len(chords) == 1 else [bpb - bpb // 2, bpb // 2]
    while todo:
        beat, _, _, what, x = heapq.heappop(todo)
        if what == "on":
            window.add(beat, x[1], x[2] if len(x) > 2 else None)
            if len(x) > 3:
                window._held[x[2]] = beat
            for ev in band.react(window.last_attack(beat), beat):
                sound(ev, beat)
        elif what == "off":
            window.release(beat, x[2])
        elif what == "write":
            chords, *ahead = (chart.bars[(x + k) % chart.length] for k in range(3))
            for ev in band.bar_events(BarContext(x, chords, split(chords), ahead[0][0], bpb, bpm, x % chart.length,
                                                 x * bpb, [(c, split(c)) for c in ahead], last and x == bars - 1)):
                push(x * bpb + ev.t_offset_ms / q, 2, "play", ev)
        elif what == "check":
            for ev in band.checkpoint(beat):
                push(beat + ev.t_offset_ms / q, 2, "play", ev)
        elif (ev := band.shape(x, beat)) is not None:
            sound(ev, beat)
    return list(zip(states, out))


def comping(bars, velocity=82, spots=(0, 1, 1.6, 2, 3, 3.6), first=0):
    return [(4 * b + s, velocity) for b in range(first, first + bars) for s in spots]


def loudness(result, kind):
    return mean(e.velocity for _, evs in result for e in evs if e.channel_kind == kind)


def off_beats(result, skip=4):
    """Where the band's off-beats land, as a fraction of the beat."""
    f = [(e.t_offset_ms / Q) % 1 for _, evs in result[skip:] for e in evs if e.pitch < 108]
    return mean(x for x in f if 0.4 < x < 0.8)


class Recorder(BandOutput):
    """Stands in for the MIDI port and keeps the messages."""

    def __init__(self):
        super().__init__()
        self.log = []

    def on(self, kind, pitch, velocity):
        self._sounding.add((kind, pitch))
        self.log.append(("on", kind, pitch, velocity))

    def off(self, kind, pitch):
        self._sounding.discard((kind, pitch))
        self.log.append(("off", kind, pitch, 0))

    def hanging(self):
        """Keys whose last message is a note-on, and keys struck twice without release."""
        held, doubled = set(), 0
        for what, kind, pitch, _ in self.log:
            if what == "on":
                doubled += (kind, pitch) in held
                held.add((kind, pitch))
            else:
                held.discard((kind, pitch))
        return held, doubled


# ----- it reacts -----------------------------------------------------------

def test_quieter_playing_gives_a_quieter_band():
    soft, usual, loud = (rehearse(comping(24, v)) for v in (52, 82, 108))
    for kind in ("bass", "drums"):
        assert loudness(soft, kind) + 5 < loudness(usual, kind) < loudness(loud, kind) - 5


def test_dynamics_follow_within_two_bars():
    r = rehearse(comping(8, 100) + comping(8, 50, first=8), bars=16)
    heat = [st.heat for st, _ in r]
    assert heat[7] > 0.7 and heat[9] < heat[7] - 0.2 and heat[10] < 0.3


def test_busier_playing_gives_a_busier_band():
    sparse = rehearse(comping(24, spots=(0, 2)))
    usual = rehearse(comping(24))
    busy = rehearse(comping(24, spots=(0, .3, .6, 1, 1.3, 1.6, 2, 2.6, 3, 3.3, 3.6)))
    for kind in ("bass", "drums"):
        n = [sum(e.channel_kind == kind for _, evs in r for e in evs) for r in (sparse, usual, busy)]
        assert n[0] < n[1] < n[2], (kind, n)
    assert busy[-1][0].bass == "walk" and sparse[-1][0].bass == "two"


@pytest.mark.parametrize("swing", [0.5, 0.58, 0.67])
def test_swing_follows_his_off_beats(swing):
    r = rehearse(comping(24, spots=(0, swing, 1, 1 + swing, 2, 3, 3 + swing)))
    assert abs(r[-1][0].swing - swing) < 0.01
    assert abs(off_beats(r) - swing) < 0.02


def test_a_constant_delay_is_not_mistaken_for_swing():
    late = [(b + 0.04, v) for b, v in comping(24)]
    assert abs(rehearse(late)[-1][0].swing - 0.6) < 0.01


def test_a_gap_invites_a_fill():
    full, gap = comping(6), [n for n in comping(6) if not 17 < n[0] < 20]    # stops early in bar 5
    answers = lambda r: [i for i, (_, evs) in enumerate(r) if any(e.layer.startswith("answer") for e in evs)]
    assert answers(rehearse(full, 6)) == []
    r = rehearse(gap, 6)
    assert answers(r)[0] == 4                                               # in that very bar
    assert sum(e.layer.startswith("answer") for e in r[5][1]) <= 1          # and he yields at once


def test_no_fills_before_he_has_played():
    assert not any(st.fill for st, _ in rehearse([], 7))


def test_long_silence_settles_instead_of_filling_every_bar():
    r = rehearse(comping(4), 16)
    fills = [st.bar_idx for st, _ in r if st.fill]
    assert all(b - a >= 2 for a, b in zip(fills, fills[1:])) and len(fills) <= 5
    assert r[-1][0].heat < r[4][0].heat


def test_kick_joins_accents_he_repeats():
    spots = (0, 1, 2, 3, 3.6)
    notes = [(4 * b + s, 112 if s == 1 else 70) for b in range(12) for s in spots]
    r = rehearse(notes, 12)
    assert r[-1][0].hits == (1.0,)
    for _, evs in r[3:]:
        assert any(e.pitch == KIT["kick"] and abs(e.t_offset_ms - Q) < 15 for e in evs)


def test_brush_swirl_runs_under_everything_and_follows_his_touch():
    level = {}
    for v in (52, 108):
        r = rehearse(comping(16, v), 16, hints=[BarHint(drums="brushes")])
        for _, evs in r:
            assert sum(e.pitch >= 108 for e in evs) == 4 or any(e.layer == "fill" for e in evs)
        level[v] = mean(e.velocity for _, evs in r for e in evs if e.pitch >= 108)
    assert level[52] + 10 < level[108]


def test_never_the_same_bar_twice():
    r = rehearse(comping(24))
    shapes = Counter(tuple((e.pitch, e.velocity, e.t_offset_ms) for e in evs) for _, evs in r)
    assert max(shapes.values()) == 1


def loud_kicks(evs):
    return sum(e.pitch == KIT["kick"] and e.velocity > 40 for e in evs)


def test_a_sudden_change_is_heard_within_a_beat():
    jump = [n for n in comping(8, 70) if n[0] < 25] + [n for n in comping(8, 105) if n[0] >= 25]
    before, after = rehearse(comping(8, 70), 8), rehearse(jump, 8)
    late = lambda r: mean(e.velocity for e in r[6][1] if e.t_offset_ms > 2 * Q and e.layer == "time")
    assert late(after) > late(before) + 6        # same bar, a beat after the jump


@pytest.mark.parametrize("usual", [55, 75, 92])
def test_a_strong_accent_gets_the_kick_at_once(usual):
    notes = comping(8, usual) + [(25.3, usual + 34)]
    evs = [e for e in rehearse(notes, 8, touch=76)[6][1] if e.layer == "react"]
    assert evs and evs[0].pitch == KIT["kick"] and abs(evs[0].t_offset_ms - 1.3 * Q) < 2


def test_steady_chords_do_not_flood_the_kick():
    notes = [(b / 2, 70 + (7 * b + 5 * i) % 11, 60 + 4 * i, 0.4) for b in range(160) for i in range(3)]
    assert mean(loud_kicks(evs) for _, evs in rehearse(notes, 20)) < 2.5


def test_a_ringing_chord_is_not_space():
    notes = [(4 * b, 78 + i, 60 + 4 * i, 3.8) for b in range(20) for i in range(4)]
    r = rehearse(notes, 20)
    assert not any(e.layer.startswith("answer") for _, evs in r for e in evs)
    assert sum(bool(st.fill) for st, _ in r) <= 5


def test_a_rolled_chord_is_one_attack():
    w = PlayerWindow()
    w.set_grid(0, 0, 60 / BPM)
    for i in range(4):
        w.add(1 + i * 0.03, 70 + i, 60 + 4 * i)
    assert w.read(4.0).density == 2 / 3 and w.last_attack(4).size == 4


def test_the_answer_uses_his_rhythm():
    phrase = [(16, 80), (17, 80), (17.6, 90), (18.6, 95)]
    r = rehearse([n for n in comping(4) if n[0] < 14.5] + phrase, 7)
    said = [round((4 * i * Q + e.t_offset_ms) / Q * 2) / 2 for i, (_, evs) in enumerate(r) for e in evs if e.layer.startswith("answer") and 4 * i * Q + e.t_offset_ms > 19 * Q]
    assert [b - said[0] for b in said] == [0, 1, 1.5, 2.5]


def test_it_learns_a_light_touch():
    heats = [st.heat for st, _ in rehearse(comping(32, 58), 32, touch=76)]
    assert mean(heats[-8:]) > mean(heats[2:6]) + 0.04 and min(heats[-8:]) > 0.3


def test_fills_lead_into_sections():
    chart = band_chart.from_song_json(DEFAULT_CHART)
    r = rehearse(comping(114), 114, chart, chart.hints)
    last_bars = {i for i, h in enumerate(chart.hints[1:]) if h.start and h.drums != "none"}
    filled = {st.bar_idx for st, _ in r if st.fill == "section"}
    assert filled <= last_bars and len(filled) >= len(last_bars) - 2
    for i in filled:                             # and every one lands
        assert loud_kicks([e for e in r[i + 1][1] if e.t_offset_ms < 50]) == 1


def test_both_players_know_the_ending():
    r = rehearse(comping(8), 8, last=True)
    st, evs = r[-1]
    assert st.ending and not r[-2][0].ending
    assert {e.channel_kind for e in evs} == {"bass", "drums"} and all(e.t_offset_ms < 1.2 * Q for e in evs)
    assert any(e.pitch == KIT["crash"] for e in evs)


# ----- it plays the right things -------------------------------------------

def test_drum_keys_match_the_offline_band():
    src = (ROOT / "logic-arranger/arranger/band.py").read_text()
    names, values = re.search(r"(KICK, .*?) = ([\d, ]+)", src).groups()
    offline = dict(zip(names.split(", "), map(int, values.split(","))))
    assert KIT == dict(kick=offline["KICK"], left=offline["SNL"], right=offline["SNR"],
                       hat=offline["HAT"], ride=offline["RIDE"], crash=offline["CRASH"])


def test_bass_plays_the_chart_and_stays_in_range():
    for r in (rehearse(comping(24)), rehearse(comping(24, spots=[i / 3 for i in range(12)]))):
        for st, evs in r:
            bass = [e for e in evs if e.channel_kind == "bass"]
            root = lambda i: {"A": 9, "D": 2, "F#": 6, "B": 11, "E": 4}[BLUES.bars[i % 12][0].root]
            if root(st.bar_idx) != root(st.bar_idx - 1) and bass[0].t_offset_ms < 50:      # not pushed ahead
                assert bass[0].pitch % 12 == root(st.bar_idx)
            assert all(28 <= e.pitch < 52 for e in bass)


def test_walking_moves():
    r = rehearse(comping(48, spots=(0, .6, 1, 1.6, 2, 2.6, 3, 3.6)), 48, band_chart.from_text("A7"))
    bars = [tuple(e.pitch for e in evs if e.channel_kind == "bass") for st, evs in r if st.bass == "walk"]
    line = [e.pitch for st, evs in r if st.bass == "walk" for e in evs if e.layer == "bass"]
    assert len(set(bars)) > 0.8 * len(bars) > 30
    assert mean(a == b for a, b in zip(line, line[1:])) < 0.12
    full = [e.duration_ms / Q for st, evs in r if st.bass == "walk" for e in evs if e.layer == "bass"]
    assert sorted(full)[len(full) // 2] > 0.8


@pytest.mark.parametrize("symbol, fifth, third", [
    ("C7#5", 8, 4), ("Calt", 8, 4), ("C13b9", 7, 4), ("C-7", 7, 3), ("Ch7", 6, 3), ("C^7", 7, 4),
    ("C6/9", 7, 4), ("Cma7", 7, 4), ("Cdim7", 6, 3), ("C7sus4", 7, 5)])
def test_chords_are_understood(symbol, fifth, third):
    h = harmony_of(band_chart.from_text(symbol).bars[0][0])
    assert h.fifth == fifth and {0, third, fifth} <= h.tones and h.tones <= h.scale


def test_repeat_signs_in_a_typed_chart():
    chart = band_chart.from_text("Am7 | % | N.C. | D7 G7")
    assert [[c.display for c in b] for b in chart.bars] == [["Am7"], ["Am7"], ["Am7"], ["D7", "G7"]]


def test_chart_feels_are_followed():
    hints = [BarHint(bass="none", drums="none")]
    assert all(not evs for _, evs in rehearse(comping(8), 8, hints=hints))
    drums = {e.pitch for _, evs in rehearse(comping(7), 7, hints=[BarHint(drums="hats")]) for e in evs if e.channel_kind == "drums"}
    assert not drums & {KIT["left"], KIT["right"], KIT["ride"]}


def test_three_four_stays_inside_the_bar():
    for _, evs in rehearse([(b, 80) for b in range(40)], 12, bpb=3):
        assert evs and all(-40 < e.t_offset_ms < 3 * Q for e in evs)


def test_song_chart():
    chart = band_chart.from_song_json(DEFAULT_CHART)
    assert chart.length == len(chart.bars) == 114 and chart.first_tick == 3840
    assert chart.hints[0].drums == "hats" and chart.hints[8].start and chart.hints[8].bass == "auto"
    with pytest.raises(band_chart.ChartError):
        band_chart.from_text("A7 | H9")


def test_reacts_to_the_real_take():
    take = [(a, v) for a, _, _, v in load_take(DEFAULT_TAKE, 3840)]
    chart = band_chart.from_song_json(DEFAULT_CHART)
    r = rehearse(take, chart.length, chart, chart.hints)
    quiet = rehearse([(b, int(v * 0.6)) for b, v in take], chart.length, chart, chart.hints)
    assert loudness(quiet, "drums") < loudness(r, "drums") - 5
    assert 0.55 < mean(st.swing for st, _ in r[8:]) < 0.67
    assert {st.bass for st, _ in r} >= {"two", "walk"}


# ----- it keeps time and lets go -------------------------------------------

def run_sim(bars=None, bpm=300, stop_after=None, chart=BLUES):
    window = PlayerWindow()
    band = ReactiveBand(window, chart.hints, seed=3)
    notes = [(b, b + 0.4, 60 + i % 5, 80) for i, (b, _) in enumerate(comping(40))]
    out = Recorder()

    async def go():
        stop = asyncio.Event()
        if stop_after is not None:
            asyncio.get_running_loop().call_later(stop_after, stop.set)
        return await play(chart, out, SimulatedPlayer(notes, lambda: window.grid), window, band,
                          bpm=bpm, count_in=1, max_bars=bars, echo_piano=True, stop=stop)
    return out, asyncio.run(go()), window


def test_plays_to_the_end_and_hears_the_player():
    out, stats, window = run_sim(bars=4)
    assert {k for w, k, *_ in out.log if w == "on"} == {"piano", "bass", "drums"}
    assert out.hanging() == (set(), 0)
    assert len(stats.build_ms) == 4
    assert stats.late_ms[0] < 5            # the brush pickup before the first downbeat, too
    assert window.read(12.0).density > 3


@pytest.mark.parametrize("after", [0.05, 0.81, 0.93, 1.237, 1.61, 2.05])
def test_nothing_hangs_when_stopped_anywhere(after):
    out, _, _ = run_sim(stop_after=after)
    assert out.log and out.hanging() == (set(), 0)


def collecting_clock(**kw):
    log = []
    cb = {}
    for name in ("piano", "bass", "drum"):
        cb[f"on_{name}_on"] = lambda p, v, n=name: log.append(("on", n, p))
        cb[f"on_{name}_off"] = lambda p, n=name: log.append(("off", n, p))
    return MasterClock(**cb, **kw), log


def test_built_in_styles_still_play_and_stop_clean():
    async def go():
        clock, log = collecting_clock()
        await clock.start(bars=BLUES.bars, bpm=300, style="swing")
        await asyncio.sleep(0.9)
        clock.set_style("bossa")
        await asyncio.sleep(0.9)
        assert clock.style == "bossa" and clock.bar_idx == 2
        await clock.stop()
        ons, offs = (Counter(x[1:] for x in log if x[0] == w) for w in ("on", "off"))
        assert ons and ons == offs
    asyncio.run(go())


def test_bars_stay_on_one_grid():
    async def go():
        loop, starts = asyncio.get_running_loop(), []
        clock, _ = collecting_clock(on_bar_start=lambda *a: starts.append(loop.time()))
        await clock.start(bars=BLUES.bars, bpm=300, style="swing", max_bars=5)
        await clock.wait()
        assert abs((starts[-1] - starts[0]) - 4 * 0.8) < 0.02 and len(starts) == 5
    asyncio.run(go())


def test_next_bar_is_written_before_the_barline():
    async def go():
        loop, written, starts = asyncio.get_running_loop(), {}, {}
        window = PlayerWindow()
        band = ReactiveBand(window, BLUES.hints, on_bar=lambda st: written.setdefault(st.bar_idx, loop.time()))
        clock, _ = collecting_clock(styles={"reactive": band}, player=window,
                                    on_bar_start=lambda i, *a: starts.setdefault(i, loop.time()))
        await clock.start(bars=BLUES.bars, bpm=300, style="reactive", max_bars=3)
        await clock.wait()
        for i in (1, 2):
            assert 0.15 < starts[i] - written[i] < 0.2           # 0.9 beat = 180 ms
    asyncio.run(go())


def test_finish_plays_an_ending_and_stops():
    window, states, out = PlayerWindow(), [], Recorder()
    band = ReactiveBand(window, BLUES.hints, seed=3, on_bar=states.append)
    notes = [(b, b + 0.4, 60, 80) for b, _ in comping(40)]

    async def go():
        finish = asyncio.Event()
        asyncio.get_running_loop().call_later(2.0, finish.set)
        await asyncio.wait_for(play(BLUES, out, SimulatedPlayer(notes, lambda: window.grid), window, band,
                                    bpm=300, count_in=1, finish=finish), 6)
    asyncio.run(go())
    assert states[-1].ending and len(states) <= 5
    assert out.hanging() == (set(), 0)


class Hooked:
    """A style that adds a note across the barline, drops one, and has a bad day."""
    lookahead_beats, checkpoint_beats = 0.9, (0.4,)

    def __init__(self):
        self.seen = []

    def bar_events(self, ctx):
        return [StyleEvent(0, "bass", 40 + ctx.bar_idx, 80, 50), StyleEvent(100, "bass", 30, 80, 50)]

    def shape(self, ev, beat):
        if ev.pitch == 41:
            raise RuntimeError("oops")
        return None if ev.pitch == 30 else replace(ev, velocity=99)

    def checkpoint(self, beat):
        self.seen.append(round(beat, 2))
        return [StyleEvent(250, "drums", 50, 70, 50)] if round(beat, 2) == 3.4 else []


def test_in_bar_hooks():
    async def go():
        loop, at, style = asyncio.get_running_loop(), [], Hooked()
        clock, log = collecting_clock(styles={"x": style})
        clock._on_drum_on = lambda p, v: at.append(loop.time())
        starts = []
        clock._on_bar_start = lambda *a: starts.append(loop.time())
        await clock.start(bars=BLUES.bars, bpm=300, style="x", max_bars=2)
        await clock.wait()
        assert [x for x in log if x[0] == "on"] == [("on", "bass", 40), ("on", "bass", 41)]
        assert style.seen == [i + 0.4 for i in range(8)]
        assert abs(at[0] - starts[0] - 0.93) < 0.01 and abs(starts[1] - starts[0] - 0.8) < 0.01
    asyncio.run(go())


def test_a_mistake_does_not_make_the_band_deaf_or_silent(monkeypatch):
    window, out = PlayerWindow(), Recorder()
    band = ReactiveBand(window, BLUES.hints, seed=3, on_bar=lambda st: 1 / 0)
    monkeypatch.setattr(band, "react", lambda *a: 1 / 0)
    monkeypatch.setattr(band._drummer.__class__, "play", lambda *a: 1 / 0)
    notes = [(b, b + 0.4, 60, 80) for b, _ in comping(40)]
    asyncio.run(play(BLUES, out, SimulatedPlayer(notes, lambda: window.grid), window, band, bpm=300, count_in=1, max_bars=3))
    assert window.read(8.0).density > 3
    assert sum(w == "on" and k == "bass" for w, k, *_ in out.log) >= 3


def test_notes_past_the_barline_do_not_delay_it():
    class Long:
        def bar_events(self, ctx):
            return [StyleEvent(0, "bass", 40, 80, 50), StyleEvent(900, "bass", 45, 80, 50)]

    async def go():
        loop, starts = asyncio.get_running_loop(), []
        clock, log = collecting_clock(styles={"x": Long()}, on_bar_start=lambda *a: starts.append(loop.time()))
        await clock.start(bars=BLUES.bars, bpm=300, style="x", max_bars=3)
        await clock.wait()
        assert all(abs(b - a - 0.8) < 0.01 for a, b in zip(starts, starts[1:]))
        assert sum(x == ("on", "bass", 45) for x in log) == 2
    asyncio.run(go())


def test_built_in_synth_keeps_overlapping_brush_strokes():
    class Synth:
        log = []
        def noteon(self, *a): self.log.append(("on", *a[:2]))
        def noteoff(self, *a): self.log.append(("off", *a))
    out = BandOutput()
    out.fluid = Synth()
    out.on("drums", 108, 60); out.on("drums", 110, 60); out.off("drums", 108)
    assert not any(x[0] == "off" for x in Synth.log)
    out.off("drums", 110)
    assert Synth.log[-1][0] == "off"


def test_only_one_band_at_a_time(monkeypatch):
    monkeypatch.setattr(band_output.mido, "get_input_names", lambda: ["Nord Grand 2", "Live Band"])
    assert band_output.band_is_playing()


# ----- output --------------------------------------------------------------

def test_channels_and_silence_on_the_midi_port():
    class Port:
        sent, closed = [], False
        def send(self, m): self.sent.append(m)
        def close(self): Port.closed = True

    out = BandOutput()
    out.router = MidiOutputRouter()
    out.router._port = Port()
    out.on("bass", 40, 80)
    out.on("drums", 86, 60)
    out.on("drums", 108, 60)
    out.close()
    notes = [(m.type, m.channel, m.note) for m in Port.sent if "note" in m.type]
    assert notes[:3] == [("note_on", 1, 52), ("note_on", 9, 86), ("note_on", 10, 108)]
    assert sorted(notes[3:]) == [("note_off", 1, 52), ("note_off", 9, 86), ("note_off", 10, 108)]
    assert {m.channel for m in Port.sent if m.type == "control_change" and m.control == 123} == {0, 1, 9, 10}
    assert Port.closed


def test_our_port_is_never_taken_for_the_piano(monkeypatch):
    monkeypatch.setattr(ports, "list_inputs", lambda: [band_output.PORT_NAME, "Nord Grand 2 MIDI Output"])
    assert ports.find_nord_input() == "Nord Grand 2 MIDI Output"
    assert ports._score(band_output.PORT_NAME) == 0


def test_asking_what_to_play(monkeypatch):
    answers = iter(["A7 | H9", "Am7 | D7", "fast", "160"])
    monkeypatch.setattr(live_band, "logic_is_running", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _="": next(answers))
    assert live_band.choose() == ["--chords", "Am7 | D7", "--bpm", "160"]


def test_options():
    assert parse_args(["--sim"]).sim == DEFAULT_TAKE
    with pytest.raises(SystemExit):
        parse_args(["--bpm", "5"])
