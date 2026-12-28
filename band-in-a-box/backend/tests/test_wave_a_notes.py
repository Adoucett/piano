"""The band's notes as of Wave A of the roadmap, bar by bar, each musician with dice of
their own. ``same_notes.json`` stays what it was: the band before its musicians were
independent. This file is the one to re-record when a change of notes is meant:

    WAVE_A_RECORD=1 python -m pytest backend/tests/test_wave_a_notes.py

See ``notes_dump.py`` to find out first what a change did, note by note.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from backend.tests.notes_dump import compare, everything
from backend.tests.test_same_notes import _hash

RECORD = Path(__file__).with_name("wave_a_notes.json")


def test_the_band_plays_what_it_played_in_wave_a():
    now = json.loads(json.dumps(everything()))
    hashes = {name: [_hash(bar) for bar in bars] for name, bars in now.items()}
    if os.environ.get("WAVE_A_RECORD") == "1":
        RECORD.write_text(json.dumps(hashes, indent=0))
        pytest.skip("recorded")
    want = json.loads(RECORD.read_text())
    different = {name: [i for i, (a, b) in enumerate(zip(hashes.get(name, []), want[name])) if a != b] for name in want if hashes.get(name) != want[name]}
    assert not different and set(want) == set(hashes), f"bars that differ: {different}"


def test_the_comparison_sees_one_changed_note():
    a = {"x": [[0, [["bass", 40, 80, 0, 100, ""]]], [1, []]]}
    b = {"x": [[0, [["bass", 41, 80, 0, 100, ""]]], [1, []]]}
    assert compare(a, a) == []
    assert compare(a, b) == [{"scenario": "x", "bars": [0], "of": 2, "notes_before": 1, "changed": {"+bass": 1, "-bass": 1}}]
