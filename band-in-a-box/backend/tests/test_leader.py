"""The AI bandleader: advice on top of his knobs, in time or not at all, and never dear.
Nothing here goes near the network."""
from __future__ import annotations

import json
from dataclasses import asdict

import pytest

from backend.bandbox.leader import Leader
from backend.bandbox.studio import Studio, clean_tweaks
from backend.director.gemini import clean, read
from backend.engine.style_reactive import Tweaks

ADVICE = {"say": "Lay out, let him talk.", "energy": -0.1, "busy": -0.2, "chords": 0.5, "fills": 0.5, "answers": 1.5, "bass": "two", "drums": "brushes", "trade": 0}


class Pipe:
    returncode = None

    def __init__(self):
        self.stdin, self.sent = self, []

    def write(self, data):
        self.sent.append(json.loads(data))


def leader(tmp_path, **k):
    told, changes = [], []
    x = Leader(tmp_path, told.append, lambda: changes.append(1), **k)
    x.on, x._process = True, Pipe()
    return x, told, changes


def go(x, a, b, about=None):
    for n in range(a, b):
        x.plan({"bar": n, "touch": 70.0, "energy": 0.1, "density": 6.0, "heat": 0.5, "busy": 0.5, "bass": "two", "drums": "ride", "away": False})
        x.bar(n, about or {"tune": "X"})


def test_an_answer_counts_from_the_next_phrase_and_runs_out(tmp_path):
    x, _, changes = leader(tmp_path)
    go(x, 0, 5)
    assert len(x._process.sent) == 1 and x._process.sent[0]["report"]["tune"] == "X"
    x.heard({"id": 1, "direction": ADVICE, "cost": 0.0003})
    go(x, 5, 7)
    assert x.advice is None                              # not in the middle of the phrase
    go(x, 7, 8)
    assert x.advice == ADVICE and changes
    x._process.returncode = 1                            # nothing more comes
    go(x, 8, 21)
    assert x.advice is None and x.over({"energy": 0.1}) == {"energy": 0.1}


def test_an_answer_that_comes_too_late_or_for_another_tune_is_dropped(tmp_path):
    x, *_ = leader(tmp_path)
    go(x, 0, 12)
    x.heard({"id": 1, "direction": ADVICE})
    go(x, 12, 14)
    assert x.advice is None
    x, *_ = leader(tmp_path)
    go(x, 0, 5)
    x.forget()
    x.heard({"id": 1, "direction": ADVICE})
    go(x, 5, 9)
    assert x.advice is None


def test_his_own_settings_are_never_overruled(tmp_path):
    x, *_ = leader(tmp_path)
    x.advice = ADVICE | {"trade": 4}
    mine = asdict(Tweaks()) | {"bass": "walk", "busy": 0.1, "chords": 0.0, "trade": 8, "follow_chords": True}
    out = mine | clean_tweaks(x.over(mine))
    assert out["bass"] == "walk" and out["trade"] == 8 and out["follow_chords"] is True
    assert out["busy"] == pytest.approx(-0.1) and out["drums"] == "brushes" and mine["busy"] == 0.1


def test_it_stops_at_the_days_limit_and_remembers_what_it_spent(tmp_path):
    x, told, _ = leader(tmp_path, cap=0.001)
    go(x, 0, 5)
    x.heard({"id": 1, "direction": ADVICE, "cost": 0.002})
    go(x, 5, 30)
    assert len(x._process.sent) == 1 and any("spent" in m.get("text", "") for m in told)
    assert Leader(tmp_path, told.append, lambda: None).info()["usd"] == 0.002


def test_nonsense_is_brought_inside_the_limits():
    wild = clean({"say": "x" * 500, "energy": 99, "busy": -7, "chords": 40, "bass": "slap", "drums": "ride", "trade": 3})
    assert wild["energy"] == 0.3 and wild["busy"] == -0.35 and wild["chords"] == 1.5 and wild["bass"] == "auto" and wild["trade"] == 0 and len(wild["say"]) == 120
    for bad in ([], "no", None):
        with pytest.raises(ValueError):
            clean(bad)
    got, cost = read({"usage": {"total_input_tokens": 1000, "total_output_tokens": 100}, "steps": [{"type": "model_output", "content": [{"type": "text", "text": json.dumps(ADVICE)}]}]})
    assert got == ADVICE | {"chapter": "", "why": "", "idea": None, "heard": ""} and cost == pytest.approx(0.00055)


def test_it_is_off_until_he_asks_and_the_knobs_go_out_unchanged(tmp_path):
    s, sent = Studio(tmp_path, silent=True), []
    s._send = lambda op, **d: sent.append((op, d))
    assert s.ai is False and s.leader.on is False and s.state()["ai"]["on"] is False
    s.do_tweak({"set": {"busy": 0.2}})
    assert sent[-1] == ("tweaks", s.tweaks) and s.tweaks["busy"] == 0.2
