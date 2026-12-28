"""Band Box: sessions on disk, the jam switch, who plays through Logic, the musicians' own words."""
from __future__ import annotations

import json
import time

import pytest

from backend.bandbox import sessions, takes
from backend.bandbox.mixer import EXPRESSION, FULL, Mixer, Strip, usual_volume
from backend.bandbox.studio import JAM, Studio
from backend.engine import band_chart
from backend.engine.genres import GENRES
from backend.engine.style_reactive import BarHint, Tweaks
from backend.bandbox.telling import Teller
from backend.tests.test_live_band import rehearse


def _items(n: int, start: int = 0, notes: bool = True) -> list[dict]:
    first = [{"n": 0, "k": "epoch", "t": 0.0, "wall": 1000.0}] if start == 0 else []
    return first + [{"n": i, "k": "in", "t": i * 0.1, "raw": [0x90 if notes else 0xB0, 60 if notes else 1, 80 if i % 2 else 0]} for i in range(max(1, start), start + n)]


def test_a_session_holds_every_note_and_reads_like_a_take(tmp_path):
    told = []
    log = sessions.SessionLog(tmp_path / "sessions", told.append)
    log.add(_items(40, notes=False), "x")                        # a pedal is not playing
    assert log.path is None
    for a in range(40, 440, 40):
        log.add(_items(40, a), "Autumn Leaves")
    name, played = log.path, log.notes
    assert played == 200 and told[-1]["on"]
    log.close()
    assert sorted(p.name for p in name.iterdir()) == ["session.jsonl.gz", "session.mid"]
    take = takes.load(name)
    assert take["complete"] and take["title"] == "Autumn Leaves"
    assert sum(i["k"] == "in" and takes._is_note(i["raw"]) for i in take["items"]) == 200
    assert [i["n"] for i in take["items"]] == sorted({i["n"] for i in take["items"]})      # none twice


def test_what_a_crash_left_is_finished_and_a_gap_is_admitted(tmp_path):
    log = sessions.SessionLog(tmp_path, on=True)
    log.add(_items(20), "a")
    log.add(_items(20, 30), "a")                                 # ten went missing
    path = log.path
    log._do("leave", None)                                       # the app dies here
    log._thread.join(5)
    with open(path / "session.jsonl", "a") as f:
        f.write('{"n": 50, "k": "in", "t"')
    take = takes.load(path)
    assert not take["complete"] and take["problems"][0]["count"] == 10
    import os
    os.utime(path / "session.jsonl", (time.time() - 999,) * 2)
    again = sessions.SessionLog(tmp_path)
    again.recover()
    again.close()
    assert (path / "session.jsonl.gz").exists() and not (path / "session.jsonl").exists()
    assert len(takes.load(path)["items"]) == len(take["items"])


def test_a_new_band_process_and_going_away_both_end_a_session(tmp_path, monkeypatch):
    log = sessions.SessionLog(tmp_path)
    log.add(_items(20), "a")
    first = log.path
    log.add(_items(20), "a")                                     # numbers start again
    assert log.path not in (None, first)
    monkeypatch.setattr(sessions, "AWAY_S", -1)
    log.tick(playing=True)
    assert log.path is not None
    log.tick(playing=False)
    assert log.path is None
    log.switch(False)
    log.add(_items(20, 20), "a")
    assert log.path is None
    log.close()
    assert len(sessions.all_of(tmp_path)) == 2


def test_one_switch_makes_it_a_jam_and_gives_back_what_was_there(tmp_path):
    s = Studio(tmp_path, silent=True)
    s.do({"do": "tweak", "set": {"interplay": True, "energy": 0.2}})
    s.do({"do": "mode", "to": "jam"})
    assert s.mode == "jam" and all(s.tweaks[k] for k in JAM) and not s.tweaks["free"]
    s.do({"do": "mode", "to": "free"})
    assert s.mode == s.state()["mode"] == "free"
    s.do({"do": "reset_tweaks"})
    assert s.mode == "free" and s.tweaks["energy"] == 0
    s.do({"do": "mode", "to": "chart"})
    assert s.mode == "chart" and s.tweaks["interplay"] and not (s.tweaks["motifs"] or s.tweaks["drive"] or s.tweaks["free"])
    with pytest.raises(ValueError):
        s.do({"do": "mode", "to": "sideways"})


def test_nobody_is_sent_to_logic_where_there_is_no_track(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"mix": {"medium-swing": {"guitar": {"on": True, "out": "logic"}}}}))
    s, told = Studio(tmp_path, silent=True), []
    s.listeners.add(told.append)
    s._heard({"ev": "logic", "on": True})
    out = lambda slot: next(x for x in s.strips if x.slot == slot).out
    assert (out("bass"), out("drums"), out("guitar")) == ("logic", "logic", "synth")
    s.do({"do": "strip", "slot": "guitar", "set": {"out": "logic"}})
    assert out("guitar") == "synth" and any(m["type"] == "no_track" and m["channel"] == 4 for m in told)
    s.do({"do": "logic_track", "slot": "guitar", "on": True})
    assert out("guitar") == "logic"
    s.do({"do": "outs", "to": "synth"})
    assert {x.out for x in s.strips} == {"synth"}
    bass = next(x for x in s.strips if x.slot == "bass")
    assert bass.volume == usual_volume(GENRES[s.genre], "bass", "synth")
    s.do({"do": "outs", "to": "logic"})
    assert (out("bass"), out("guitar"), bass.volume) == ("logic", "logic", 100)


class _Port:
    def __init__(self):
        self.sent = []

    def __getattr__(self, name):
        return lambda *a, **k: self.sent.append((name, *a, k.get("channel")))


def test_the_piano_in_logic_is_muted_and_never_left_muted():
    m = Mixer()
    assert m.set_logic_piano(True) is None and m._router is None
    m._router = port = _Port()
    m.set_logic_piano(False)
    assert port.sent == [("control_change", EXPRESSION, 0, 0)]
    m.remind_logic()                                             # Logic forgets; we say it again
    assert port.sent == [("control_change", EXPRESSION, 0, 0)] * 2
    m.shut_down()
    assert ("control_change", EXPRESSION, 127, 0) in port.sent


def test_the_master_fader_reaches_logic():
    m = Mixer()
    m.strips = {"bass": Strip("bass", out="logic"), "drums": Strip("drums", out="logic")}
    m._router = port = _Port()
    genre = GENRES["medium-swing"]
    m.set_gain(genre, FULL / 2)
    m.on("bass", 40, 80)
    m.on("drums", 38, 80)
    assert ("control_change", EXPRESSION, 64, 9) in port.sent and ("control_change", EXPRESSION, 64, 10) in port.sent
    assert [x[2] for x in port.sent if x[0] == "note_on"] == [40, 80]
    m.set_gain(genre, 1.0)                                       # never louder than Logic's own mix
    assert port.sent[-1] == ("control_change", EXPRESSION, 127, 10)


@pytest.mark.parametrize("genre", ["medium-swing", "bossa", "funk", "gypsy"])
def test_every_musician_says_what_they_do_and_no_note_changes(genre, monkeypatch):
    chart = band_chart.Chart("x", band_chart._bars("Dm7 | G7 | Cmaj7 | A7b9 | Dm7 G7 | Em7 A7 | Fm7 Bb7 | Cmaj7", "x"),
                             [BarHint(start=i % 8 == 0) for i in range(8)], None, 4)
    play = lambda: [[(e.pitch, e.velocity, e.t_offset_ms) for e in events]
                    for _, events in rehearse([], 24, chart, chart.hints, genre=GENRES[genre], tweaks=Tweaks(drive=True, trade=4, interplay=True))]
    plain, teller, said = play(), Teller(), []
    from backend.engine.style_reactive import ReactiveBand
    bar_events = ReactiveBand.bar_events

    def and_tell(self, ctx):
        told = self.on_bar

        def on_bar(it):
            said.append((teller.people(self, it), teller.band(it)))
            if told:
                told(it)
        self.on_bar = on_bar
        try:
            return bar_events(self, ctx)
        finally:
            self.on_bar = told

    monkeypatch.setattr(ReactiveBand, "bar_events", and_tell)
    assert play() == plain
    assert len(said) >= 24
    for people, along in said:
        assert along.endswith(".") and {"bass", "drums"} <= set(people)
        assert all(p["does"] and 0 <= p["level"] <= 1 for p in people.values())
    assert any("Soloing" in p["drums"]["does"] for p, _ in said)
