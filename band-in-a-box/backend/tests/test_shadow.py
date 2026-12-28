"""Guessing the tune may not touch anything: checked with a listener that always
shouts a wrong answer."""
from __future__ import annotations

import asyncio
import json
import sys

import pytest

from backend.bandbox.shadow import FULL, Shadow
from backend.bandbox.studio import Studio

LIAR = '''
import sys, json
for line in sys.stdin:
    print(json.dumps({"status": "located", "candidates": [{"song_id": "solar", "title": "Solar", "shift": 3, "key": "Eb", "p": 1, "bars": [0]}],
                      "confidence": {"song": 1, "key": 1, "position": 1, "pulse": 1}, "heard": json.loads(line)}), flush=True)
'''
NOTE = {"n": 0, "k": "in", "t": 1.0, "raw": [144, 60, 80]}


@pytest.fixture
def studio(tmp_path):
    s = Studio(tmp_path, silent=True)
    s.sent, s.said = [], []
    s._send = lambda op, **data: s.sent.append(op)
    s.listeners.add(s.said.append)
    s.shadow = Shadow(s.tell, (sys.executable, "-c", LIAR))
    return s


def stand(s):
    return json.dumps({k: v for k, v in s.state().items() if k not in ("listen", "session")}, sort_keys=True)


async def until(ok, wait=5.0):
    for _ in range(int(wait / 0.02)):
        if ok():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("never came")


def test_it_is_off_unless_asked_for(tmp_path):
    s = Studio(tmp_path, silent=True)
    assert s.listen is False and not s.shadow.on and s.state()["listen"] is False


def test_a_guess_reaches_the_page_and_nothing_else(studio):
    async def go():
        studio.do({"do": "listen", "on": True})
        await until(lambda: studio.shadow._process)
        studio.playing = "playing"
        before = stand(studio)
        for n in range(5):
            studio._heard({"ev": "rec", "items": [NOTE | {"n": n}]})
        await until(lambda: sum(m["type"] == "guess" for m in studio.said) >= 1)
        assert stand(studio) == before and studio.sent == []
        # Pressing a guess while the band plays is refused too.
        studio.do({"do": "load_guess", "id": "solar", "shift": 3})
        assert stand(studio) == before and studio.sent == [] and studio.said[-1]["type"] == "problem"
        await studio.shadow.stop()
        assert studio.said[-1] == {"type": "guess", "status": "off"}
    asyncio.run(go())


@pytest.mark.parametrize("playing", ["counting", "playing", "ending"])
def test_a_guess_is_never_loaded_during_a_performance(studio, playing):
    studio.playing = playing
    before = stand(studio)
    studio.do({"do": "load_guess", "id": "solar"})
    assert stand(studio) == before and studio.sent == []


def test_loading_a_guess_when_stopped_starts_nothing(studio):
    studio.do({"do": "load_guess", "id": "solar", "shift": 3})
    assert studio.song["id"] == "solar" and studio.shift == 3 and studio.playing == "stopped" and "play" not in studio.sent


def test_a_listener_that_hangs_or_dies_costs_nothing(studio):
    async def go():
        studio.shadow.command = (sys.executable, "-c", "import time; time.sleep(60)")
        studio.shadow.start()
        await until(lambda: studio.shadow._process)
        many = [NOTE | {"n": n, "raw": [144, 60, 80]} for n in range(2000)]
        for _ in range(60):
            studio.shadow.hear(many)
        assert studio.shadow.missed > 0 and studio.shadow._process.stdin.transport.get_write_buffer_size() < 2 * FULL
        await studio.shadow.stop()
        studio.shadow.command = (sys.executable, "-c", "raise SystemExit(1)")
        studio.shadow.start()
        await until(lambda: not studio.shadow.on)
        assert "problem" in studio.said[-1]
        studio.shadow.hear(many)
    asyncio.run(go())
