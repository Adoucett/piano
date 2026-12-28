"""Band Box: styles, songbook, arranging, the band's process, the server, listening."""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.analysis.changes import parse_chord_symbol
from backend.bandbox import listen, server, songs
from backend.bandbox.arrange import CYCLES, arrange, bar_of
from backend.bandbox.mixer import strips_for
from backend.bandbox.studio import Studio, clean_tweaks
from backend.engine import band_chart
from backend.engine.genres import GENRES
from backend.engine.style_reactive import BarHint, Tweaks
from backend.tests.test_live_band import rehearse

ROOT = Path(__file__).resolve().parents[2]
LIB = songs.Library()


# ----- styles ------------------------------------------------------------------------

def test_there_are_32_styles_and_jazz_leads():
    assert len(GENRES) == 32
    assert next(iter(GENRES.values())).family == "Jazz"
    assert sum(g.family == "Jazz" for g in GENRES.values()) == 16


@pytest.mark.parametrize("name", list(GENRES))
def test_every_style_plays_all_its_instruments(name):
    g = GENRES[name]
    meter = g.meter or 4
    chart = band_chart.Chart("x", band_chart._bars("Dm7 | G7 | Cmaj7 | A7b9 | Dm7 G7 | Em7 A7 | Fm7 Bb7 | Cmaj7", "x"),
                             [BarHint(start=i % 8 == 0) for i in range(8)], None, meter)
    out = rehearse([], 24, chart, chart.hints, bpb=meter, bpm=g.bpm, genre=g, tweaks=Tweaks(drive=True, energy=0.3))
    heard = {e.channel_kind for _, events in out for e in events}
    # A style may leave the drums out; what is on its mixer must otherwise play.
    want = {s.slot for s in strips_for(g, False)} - ({"drums"} if name == "gypsy" else set())
    assert want <= heard
    for _, events in out:
        for e in events:
            assert 0 < e.velocity < 128 and 0 <= e.pitch < 128 and e.duration_ms > 0
            if e.channel_kind == "bass":
                assert 23 <= e.pitch <= 60


def test_a_fixed_swing_is_kept():
    chart = band_chart.Chart("x", band_chart._bars("Dm7 | G7 | Cmaj7 | Cmaj7", "x"), [BarHint()] * 4, None, 4)
    seen = {round(state.swing, 2) for state, _ in rehearse([], 12, chart, chart.hints, bpm=140, tweaks=Tweaks(swing=0.55))}
    assert seen == {0.55}


# ----- songbook ------------------------------------------------------------------------

def test_the_songbook_loads_and_every_chord_can_be_read_in_any_key():
    index = LIB.index()
    assert sum("Jazz 1460" in row[7] for row in index) == 1460
    for i, *_ in index[::9]:
        s = LIB.get(i)
        for shift in (0, 5, -3):
            for bar in songs.in_key(s, shift)[1]:
                assert all(parse_chord_symbol(c) for c in bar.split()), (i, bar)


@pytest.mark.parametrize("tune, bars", [("autumn-leaves", 32), ("solar", 12), ("blue-bossa", 16), ("all-the-things-you-are", 36), ("misty", 32)])
def test_repeats_are_played_the_right_number_of_times(tune, bars):
    assert len(LIB.get(tune)["bars"]) == bars


def test_at_least_fifty_progressions():
    all_ = songs.progressions()
    assert len(all_) >= 50 and len({p["id"] for p in all_}) == len(all_)
    assert all(parse_chord_symbol(c) for p in all_ for b in p["bars"] for c in b.split())


def test_keys_are_guessed_from_the_chords():
    right = [songs.guess_key(LIB.get(e[0])["bars"]) == (s["key"], s["minor"]) for e in LIB.index()[::20] for s in [LIB.get(e[0])]]
    assert np.mean(right) > 0.75


def test_typed_chords_survive_a_round_trip_and_nonsense_is_refused():
    bars, marks = songs.parse_text("[A] Am7 | D7 | Gmaj7 | %\n[B] Cm7 F7 | Bbmaj7")
    assert bars == ["Am7", "D7", "Gmaj7", "Gmaj7", "Cm7 F7", "Bbmaj7"] and marks["4"] == "B"
    assert songs.parse_text(songs.to_text({"bars": bars, "marks": marks})) == (bars, marks)
    with pytest.raises(songs.SongError):
        songs.parse_text("hello there")


def test_saving_changing_and_removing(tmp_path):
    lib = songs.Library(tmp_path)
    a = lib.save({"title": "Mine", "bars": ["Am7", "D7"]})
    b = lib.save({"title": "Mine", "bars": ["Am7", "D7"]})
    assert a["id"] != b["id"]
    lib.save(a | {"bars": ["Cm7", "F7"]})
    assert lib.get(a["id"])["bars"] == ["Cm7", "F7"]
    lib.remove(a["id"])
    assert [s["id"] for s in lib.mine() if s["id"].startswith("my-")] == [b["id"]]
    assert len(list((tmp_path / "removed").iterdir())) == 1          # kept, not destroyed
    for bad in ("../settings", "autumn-leaves", "my-../../x"):
        with pytest.raises(songs.SongError):
            lib.remove(bad)


# ----- arranging -------------------------------------------------------------------------

def test_a_loop_plays_only_its_bars():
    p = arrange(LIB.get("autumn-leaves"), loop=(4, 8))
    assert set(p["where"]) == {4, 5, 6, 7} and p["chorus"] == 4


@pytest.mark.parametrize("cycle, keys", [("off", 1), ("fourths", 12), ("half-steps", 12), ("whole-steps", 6), ("minor-thirds", 4)])
def test_going_through_the_keys(cycle, keys):
    assert set(CYCLES) >= {cycle}
    p = arrange(songs.progressions()[0], cycle=cycle)
    assert len({k["key"] for k in p["printed"]}) == keys


def test_an_introduction_is_played_once():
    p = arrange({"bars": ["C", "D", "E", "F"], "intro": 1, "key": "C"}, choruses=3)
    assert p["where"] == [0, 1, 2, 3, 1, 2, 3, 1, 2, 3] and p["last"] == 11 and bar_of(p, 2) == 2


@pytest.mark.parametrize("tune, home", [("autumn-leaves", "G"), ("solar", "C"), ("blue-bossa", "C")])
def test_the_band_ends_at_home(tune, home):
    assert parse_chord_symbol(arrange(LIB.get(tune))["hints"][0]["home"]).root == home


def test_knobs_cannot_be_turned_too_far():
    assert clean_tweaks({"energy": 9, "swing": None, "bass": "tuba", "trade": 4, "what": 1}) == {"energy": 0.4, "swing": None, "trade": 4}


# ----- the band's process, silent -----------------------------------------------------------

def test_the_band_plays_changes_and_leaves_when_the_app_goes():
    p = subprocess.Popen([sys.executable, "-m", "backend.bandbox.band"], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                         env={**os.environ, "BANDBOX_SILENT": "1"})
    got: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: [got.put(json.loads(line)) for line in p.stdout], daemon=True).start()

    def until(kind, ok=lambda e: True, wait=8.0):
        end = time.time() + wait
        while time.time() < end:
            e = got.get(timeout=max(0.01, end - time.time()))
            assert e["ev"] != "problem", e
            if e["ev"] == kind and ok(e):
                return e
        raise AssertionError(f"no {kind}")

    def sheet(genre, rev, **how):
        a = arrange(LIB.get("autumn-leaves"), genre=genre, **how)
        return {k: a[k] for k in ("bars", "hints", "where", "meter", "chorus", "lead_in", "last")} | {"genre": genre, "rev": rev, "level": 0.8}

    def send(op, **c):
        p.stdin.write(json.dumps({"op": op, **c}) + "\n")
        p.stdin.flush()

    try:
        until("ready")
        send("play", bpm=300, count_in=1, at=0, strips=[vars(s) for s in strips_for(GENRES["medium-swing"], False)], tweaks=vars(Tweaks()), **sheet("medium-swing", 1))
        assert until("bar")["bar"] == 0
        until("bar", lambda e: e["bar"] == 2)
        send("chart", **sheet("jazz-waltz", 2, shift=3))         # goes on from where it was
        e = until("bar", lambda e: e["rev"] == 2)
        assert e["meter"] == 3 and 3 <= e["bar"] <= 5
        send("chart", at=16, **sheet("bossa", 3))
        assert until("bar", lambda e: e["rev"] == 3)["bar"] == 16
        send("player", slot="bass", who="driver")               # someone else sits down, someone leaves
        send("strip", slot="drums", on=False)
        until("plan", lambda e: e["bar"] >= 18)
        send("stop", now=False)
        until("ending")
        assert until("stopped")["rev"] == 3
        p.stdin.close()
        assert p.wait(6) == 0
    finally:
        p.kill()


# ----- the server ------------------------------------------------------------------------------

@pytest.fixture
def client(tmp_path):
    app = server.make_app(Studio(tmp_path, silent=True))
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        yield c


def test_the_server_answers_only_its_own_page(client):
    assert client.get("/api/library").status_code == 200
    assert client.get("/api/library", headers={"Origin": "http://127.0.0.1:8765"}).status_code == 200
    assert client.get("/api/library", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/library", headers={"Host": "evil.example"}).status_code == 403
    with pytest.raises(Exception):
        with client.websocket_connect("/ws", headers={"Host": "127.0.0.1:8765", "Origin": "https://evil.example"}) as ws:
            ws.receive_json()


def test_songs_can_be_added_edited_and_removed_from_the_page(client):
    got = client.post("/api/add", json={"text": "Dm7 | G7 | Cmaj7 | %"}).json()
    assert got["kind"] == "chords" and got["key"] == "C"
    saved = client.post("/api/songs", json={"title": "T", "text": "[A] Dm7 | G7 | Cmaj7 | %"}).json()
    assert client.get(f"/api/songs/{saved['id']}").json()["text"].startswith("[A]")
    assert client.post("/api/songs", json={"title": "T", "text": "Dm7 | what"}).status_code == 400
    assert client.post("/api/add", json={"text": "http://localhost/secret"}).status_code == 400
    assert client.delete(f"/api/songs/{saved['id']}").status_code == 200
    assert client.delete("/api/songs/autumn-leaves").status_code == 400


def test_the_live_connection_changes_and_remembers(client, tmp_path):
    def state(ws, ok):
        for _ in range(60):
            m = ws.receive_json()
            if m["type"] == "state" and ok(m):
                return m
        raise AssertionError("never came")

    with client.websocket_connect("/ws", headers={"Host": "127.0.0.1:8765"}) as ws:
        state(ws, lambda m: True)
        for m in ({"do": "load", "id": "solar"}, {"do": "genre", "id": "bossa"}, {"do": "shift", "by": 2}, {"do": "strip", "slot": "bass", "set": {"volume": 40}}):
            ws.send_json(m)
        m = state(ws, lambda m: m["strips"][0]["volume"] == 40)
        assert (m["song"]["id"], m["genre"], m["shift"], m["printed"][0]["key"]) == ("solar", "bossa", 2, "D")
        ws.send_json({"do": "nonsense"})
        while ws.receive_json()["type"] != "problem":
            pass
        ws.send_json({"do": "load", "id": "misty"})
        state(ws, lambda m: m["song"]["id"] == "misty")
        ws.send_json({"do": "load", "id": "solar"})
        m = state(ws, lambda m: m["song"]["id"] == "solar")
        assert (m["genre"], m["shift"]) == ("bossa", 2)


def test_the_players_you_pick_stay_with_you(client):
    kinds = client.get("/api/library").json()["players"]
    assert {p["id"] for p in kinds["bass"]} >= {"neutral", "anchor", "driver"}
    with client.websocket_connect("/ws", headers={"Host": "127.0.0.1:8765"}) as ws:
        for m in ({"do": "player", "slot": "bass", "who": "anchor"}, {"do": "genre", "id": "funk"}):
            ws.send_json(m)
        while (m := ws.receive_json())["type"] != "state" or m["genre"] != "funk":
            pass
        assert m["players"] == {"bass": "anchor"}                 # the same bassist in another style
        ws.send_json({"do": "player", "slot": "bass", "who": "nobody"})
        while ws.receive_json()["type"] != "problem":
            pass


def test_picked_players_survive_a_restart(tmp_path):
    first = Studio(tmp_path, silent=True)
    first.do({"do": "player", "slot": "drums", "who": "late-night"})
    first._write_settings()
    assert Studio(tmp_path, silent=True).players == {"drums": "late-night"}
    (tmp_path / "settings.json").write_text('{"players": {"drums": "gone", "tuba": "anchor"}}')
    assert Studio(tmp_path, silent=True).players == {}


# ----- listening ----------------------------------------------------------------------------------

def _recording(changes: list[str], bpm: float, times: int) -> np.ndarray:
    """A plain trio in sines and noise: bass on one and three, a chord on every beat, a tick on the beat."""
    sr, q = listen.SR, 60 / bpm
    out = np.zeros(int(sr * (q * 4 * len(changes) * times + 1.5)), np.float32)
    rng = np.random.default_rng(1)
    tones = {"m7": (0, 3, 7, 10), "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11)}

    def note(at, pitch, length, level):
        t = np.arange(int(length * sr)) / sr
        f = 440 * 2 ** ((pitch - 69) / 12)
        wave = sum(np.sin(2 * np.pi * f * k * t) / k ** 1.5 for k in (1, 2, 3, 4)) * np.exp(-2.5 * t) * level
        i = int(at * sr)
        out[i:i + len(t)] += wave[:len(out) - i]

    for bar, c in enumerate(changes * times):
        m = parse_chord_symbol(c)
        root = songs.pc(m.root)
        for beat in range(4):
            at = 0.5 + (bar * 4 + beat) * q
            click = rng.standard_normal(600) * np.exp(-np.arange(600) / 90) * (0.5 if beat else 0.8)
            i = int(at * sr)
            out[i:i + 600] += click
            if beat % 2 == 0:
                note(at, 36 + root + (7 if beat else 0) - (12 if root > 4 else 0), q * 1.9, 0.9)
            for t in tones[m.quality]:
                note(at, 60 + (root + t) % 12, q * 0.9, 0.22)
    return out / np.abs(out).max()


def test_it_hears_the_chords_of_a_plain_trio():
    changes = ["Dm7", "G7", "Cmaj7", "Cmaj7", "Gm7", "C7", "Fmaj7", "Fmaj7"]
    song = listen.song_from(listen.hear(_recording(changes, 120, 4)), "x", {})
    assert abs(song["bpm"] - 120) <= 1 and song["meter"] == 4
    right = max(np.mean([a == changes[(i + k) % 8] for i, a in enumerate(song["bars"])]) for k in range(8))
    assert right > 0.8
    assert len(song["bar_times"]) == len(song["bars"])


def test_silence_and_missing_files_are_explained(tmp_path):
    with pytest.raises(listen.Unheard):
        listen.decode(tmp_path / "nothing.mp3")
    with pytest.raises(listen.Unheard):
        listen.hear(np.zeros(listen.SR * 10, np.float32) + 1e-6)


def test_a_player_kept_on_logic_still_sounds_when_logic_is_closed(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"mix": {"medium-swing": {"drums": {"out": "logic", "volume": 90}}}}))
    studio = Studio(tmp_path, silent=True)
    drums = lambda: next(s for s in studio.strips if s.slot == "drums")
    assert (drums().out, drums().volume) == ("synth", 90)
    studio._heard({"ev": "logic", "on": True})
    assert drums().out == "logic"
