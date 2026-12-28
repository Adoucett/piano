"""What leaves the band: solo, panic, a slow app, recording and replay. All silent."""
from __future__ import annotations

import asyncio
import json
import random
import time
from dataclasses import asdict
from types import SimpleNamespace

import pytest

from backend.bandbox import band as band_module, takes
from backend.bandbox.arrange import arrange
from backend.bandbox.band import BandProcess, Piano, Recorder
from backend.bandbox.mixer import Mixer, strips_for
from backend.bandbox.replay import replay
from backend.bandbox.songs import Library
from backend.bandbox.studio import Studio
from backend.engine.genres import GENRES
from backend.engine.style_reactive import Tweaks
from backend.engine.virtual_time import run_virtual

LIB = Library()


class Wire:
    def __init__(self):
        self.sent = []

    def __getattr__(self, name):
        return lambda *a, **k: self.sent.append((name, *a, k.get("channel")))


@pytest.fixture
def mixer():
    m = Mixer()
    m.set_strips(strips_for(GENRES["medium-swing"], True))
    m._router = Wire()
    for s in m.strips.values():
        s.out = "logic"
    return m


def test_solo_lets_go_of_everyone_else(mixer):
    mixer.on("bass", 40, 80)
    mixer.on("drums", 42, 80)
    mixer.update("bass", solo=True)
    assert {k[0] for k in mixer._held} == {"bass"}
    mixer.on("drums", 38, 80)
    assert ("drums", 38) not in mixer._held


def test_turning_a_knob_does_not_cut_a_note(mixer):
    mixer.on("bass", 40, 80)
    mixer.update("bass", volume=50)
    assert ("bass", 40) in mixer._held


def test_panic_silences_the_band_leaves_his_piano_and_lasts(mixer):
    mixer.on("bass", 40, 80)
    mixer.panic()
    assert not mixer._held and any(x[0] == "note_off" for x in mixer._router.sent)
    quiet = {x[-1] for x in mixer._router.sent if x[0] == "all_notes_off"}
    assert quiet == {1, 2, 3, 4, 5, 6, 7, 9, 10}
    n = len(mixer._router.sent)
    mixer.on("bass", 41, 80)
    assert len(mixer._router.sent) == n
    mixer.reopen()
    mixer.on("bass", 41, 80)
    assert len(mixer._router.sent) == n + 1


def test_a_note_he_holds_while_the_band_starts_is_known_and_let_go_of_when_unplugged():
    async def go():
        shown, band = [], asyncio.Queue()
        piano = Piano(shown.append)
        piano.hand_on({"kind": "note_on", "pitch": 60, "velocity": 70, "t_perf": 1.0})
        piano.hand_on({"kind": "sustain", "pressed": True, "t_perf": 1.1})
        await piano.start(None, band)
        first = band.get_nowait()
        assert (first["kind"], first["keys"], first["pedal"]) == ("state", {60: 1.0}, True)
        piano.hand_on({"kind": "gone", "t_perf": 2.0})
        assert band.get_nowait()["kind"] == "gone" and shown[-1]["keys"] == [60] and not piano._down
    asyncio.run(go())


def test_a_slow_app_loses_pictures_but_no_recording():
    b = BandProcess()
    for _ in range(5000):
        b.show("frame", hits={}, keys=[])
        b.rec("in", raw=[144, 60, 1])
    assert b.out.qsize() == band_module.BEHIND
    b.flush()
    got = []
    while not b.out.empty():
        m = b.out.get()
        got += m.get("items", [])
        assert len(json.dumps(m)) < 2**21
    assert [i["n"] for i in got] == list(range(5000))


def test_a_full_recorder_says_what_is_missing():
    rec = Recorder(room=10)
    for i in range(25):
        rec("in", raw=[144, 60, 1])
    buffer = takes.TakeBuffer()
    while rec.items:
        buffer.add(rec.take())
    info = buffer.info()
    assert not info["complete"] and any(p["count"] == 15 for p in info["problems"])


# ----- a whole session in pretended time --------------------------------------------------

def sheet(genre, rev, song="autumn-leaves", **how):
    a = arrange(LIB.get(song), genre=genre, **how)
    return {k: a[k] for k in ("bars", "hints", "where", "meter", "chorus", "lead_in", "last")} | {"genre": genre, "rev": rev, "level": 0.8}


def start(genre="medium-swing", rev=1, **more):
    return {"op": "play", "bpm": 180, "count_in": 1, "at": 0, "strips": [asdict(s) for s in strips_for(GENRES[genre], False)],
            "tweaks": vars(Tweaks()), "players": {}, **sheet(genre, rev), **more}


async def session(commands, seconds, piano=True):
    """A band process given commands at moments, and a pianist who plays random chords."""
    loop = asyncio.get_running_loop()
    b = BandProcess()
    b.mixer.silent = True
    b.rec.now = b.piano.now = loop.perf_counter
    b.rec("epoch", wall=0.0, code=band_module._code_version())
    if piano:
        b.piano.name = "Nord"
        b.rec("in_open", name="Nord")
    dice, t, things = random.Random(3), 100.2, [(100 + at, "cmd", c) for at, c in commands]
    while piano and t < 100 + seconds:
        length = dice.uniform(0.05, 0.6)
        for p in dice.sample(range(48, 80), 3):
            v = dice.randint(40, 100)
            things += [(t, "in", {"kind": "note_on", "pitch": p, "velocity": v, "channel": 0, "raw": [144, p, v]}),
                       (t + length, "in", {"kind": "note_off", "pitch": p, "velocity": 0, "channel": 0, "raw": [128, p, 0]})]
        t += length + dice.uniform(0.02, 0.9)
    for at, kind, what in sorted(things, key=lambda x: x[0]):
        await asyncio.sleep(max(0, at - loop.time()))
        if kind == "cmd":
            await b.obey(dict(what))
        else:
            b.piano.hand_on(what | {"t_perf": loop.perf_counter()})
    await asyncio.sleep(max(0, 100 + seconds - loop.time()))
    return b


def record(commands, seconds, window=300.0, **more):
    b = run_virtual(session(commands, seconds, **more), start=99.0)
    buffer = takes.TakeBuffer(seconds=window)
    while b.rec.items:
        buffer.add(b.rec.take())
    return b, json.loads(json.dumps(buffer.snapshot()))


BUSY = [(0, {"op": "piano", "name": None}), (0.5, start()), (6.1, {"op": "tempo", "bpm": 200}), (9, {"op": "chart", **sheet("medium-swing", 2, shift=3)}),
        (12, {"op": "strip", "slot": "drums", "on": False}), (15, {"op": "strip", "slot": "drums", "on": True}), (17, {"op": "player", "slot": "bass", "who": "driver"}),
        (20, {"op": "chart", **sheet("bossa", 3)}), (26, {"op": "stop", "now": False})]


def test_a_take_keeps_everything_and_every_planned_note_is_accounted_for():
    _, take = record(BUSY, 34)
    assert take["complete"]
    by = lambda k: [i for i in take["items"] if i["k"] == k]
    planned, dropped, on = {i["id"] for i in by("planned")}, {i["id"] for i in by("dropped")}, [i["id"] for i in by("on") if i["id"]]
    assert len(on) == len(set(on)) > 300 and not dropped & set(on)
    assert planned <= dropped | set(on)
    assert {i["why"] for i in by("dropped")} >= {"muted"}
    down = {}
    for i in take["items"]:
        if i["k"] in ("on", "off"):
            key = i["out"], i["ch"], i["key"]        # two of our notes can share one: struck twice, let go once
            assert i["k"] == "on" or down.get(key)
            down[key] = i["k"] == "on"
    assert not any(down.values())


def test_a_take_from_the_start_plays_again_note_for_note():
    _, take = record(BUSY, 34)
    new, report = replay(take)
    assert report["exact"] and report["same"] == report["before"] > 300, report
    human = lambda t: [(round(i["t"], 4), i["raw"]) for i in t["items"] if i["k"] == "in"]
    assert human(new) == human(take)


def test_other_players_change_only_a_replay_that_asks_for_them():
    _, take = record([(0.5, start())], 20)
    before = json.dumps(take)
    _, report = replay(take, players={"bass": "driver"})
    assert report["changed"] and not report["exact"] and report["different_by_slot"].get("bass")
    _, report = replay(take, genre="bossa")
    assert report["only_after"]
    assert json.dumps(take) == before


def test_a_take_can_be_heard_with_the_band_playing_to_each_other():
    _, take = record([(0.5, start(genre="soul-jazz"))], 25)
    with_it, report = replay(take, interplay=True)
    assert report["changed"] and report["only_after"]
    _, again = replay(with_it)                   # and that take repeats itself exactly
    assert again["exact"], again
    _, back = replay(with_it, interplay=False)
    assert back["only_before"] and back["after"] == report["before"]


def test_a_take_that_begins_in_the_middle_plays_but_does_not_claim_to_be_exact():
    _, take = record([(0.5, start()), (8, {"op": "tempo", "bpm": 210})], 40, window=15)
    new, report = replay(take)
    assert report["after"] > 50 and not report["exact"] and not report["from_the_start"]
    bars = lambda t: [(i["bar"], round(i["at"], 2)) for i in t["items"] if i["k"] == "bar"]
    assert bars(new)[:5] == bars(take)[:5]


def test_playing_without_the_band_is_kept_too():
    _, take = record([], 10)
    assert take["complete"] and sum(i["k"] == "in" for i in take["items"]) > 20
    with pytest.raises(ValueError):
        replay(take)


@pytest.mark.parametrize("at", [0.6, 1.0, 3.33, 3.6, 7.77])
def test_panic_stops_at_once_and_the_band_can_start_again(at):
    b, take = record([(0.5, start()), (at, {"op": "panic"}), (at + 2, start(rev=2))], at + 8)
    moment = next(i["t"] for i in take["items"] if i["k"] == "panic")
    again = next(i["t"] for i in take["items"] if i["k"] == "cmd" and i["t"] > moment + 1)
    assert not [i for i in take["items"] if i["k"] == "on" and moment <= i["t"] < again]
    assert [i for i in take["items"] if i["k"] == "on" and i["t"] > again]


def test_a_new_chart_during_the_ending_still_ends():
    b, take = record([(0.5, start()), (10, {"op": "stop", "now": False}), (10.05, {"op": "chart", **sheet("bossa", 2)})], 30)
    assert [i for i in take["items"] if i["k"] == "stopped"]


def test_opening_the_sounds_does_not_hold_up_the_beat():
    async def go():
        b = BandProcess()
        b.mixer.silent, b.clock = False, SimpleNamespace()
        b.mixer.prepare = lambda outs: time.sleep(0.3)
        worst, t = 0.0, time.perf_counter()
        job = asyncio.create_task(b._prepare({"synth"}))
        while not job.done():
            await asyncio.sleep(0.001)
            worst, t = max(worst, time.perf_counter() - t), time.perf_counter()
        return worst
    assert asyncio.run(go()) < 0.1


def test_save_take_from_the_app(tmp_path):
    _, take = record([(0.5, start())], 6)

    async def go():
        s = Studio(tmp_path, silent=True)
        said = []
        s.listeners.add(said.append)
        s.do({"do": "save_take"})
        assert said.pop()["type"] == "problem"
        s._heard({"ev": "rec", "items": take["items"]})
        s.do({"do": "save_take"})
        await s._saving
        return said[-1]
    got = asyncio.run(go())
    assert got["type"] == "take" and got["complete"] and got["notes"] > 5
    assert takes.load(got["path"])["items"] and (tmp_path / "takes").exists()


def test_a_shared_key_is_recorded_as_let_go_only_when_it_is():
    from backend.bandbox.mixer import Mixer, Strip
    m, sent = Mixer(), []
    m.silent = True
    m.set_strips([Strip("drums", program=0)])
    m.on_sent = lambda what, slot, pitch, velocity, where: sent.append((what, pitch))
    m._where = lambda s, pitch: ("synth", 9, 38)          # two of our notes, one key
    m.on("drums", 38, 80)
    m.on("drums", 40, 80)
    m.off("drums", 38)
    assert sent == [("on", 38), ("on", 40)]
    m.off("drums", 40)
    assert sent[2:] == [("off", 40)]
