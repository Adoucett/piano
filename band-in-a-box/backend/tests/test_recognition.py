"""Tests for backend.recognition (offline tune recognition from live MIDI).

Run with::

    BANDBOX_SILENT=1 .venv/bin/python -m pytest -q -p no:cacheprovider backend/tests/test_recognition.py
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.bandbox.songs import Library
from backend.live_band import DEFAULT_TAKE
from backend.midi.simulated_player import load_take
from backend.recognition import Candidate, Guess, Index, Recogniser
from backend.recognition.benchmark import split_groups
from backend.recognition.chords import symbol_to_chord_id, transpose_chord_id
from backend.recognition.index import transposed_slots
from backend.recognition.recogniser import MAX_WINDOW_SEGS
from backend.recognition.simulate import (
    simulate_free_noodling,
    simulate_random_progression,
    simulate_song,
    take_to_midi_events,
)


@pytest.fixture(scope="module")
def songbook() -> tuple[list[dict], dict[str, dict], Index]:
    lib = Library()
    songs = [lib.get(row[0]) for row in lib.index()]
    by_id = {s["id"]: s for s in songs}
    idx = Index.build(songs)
    return songs, by_id, idx


def test_index_correctness_and_transposition(songbook, tmp_path: Path) -> None:
    songs, _, idx = songbook
    assert len(idx) == len(songs)
    assert len(idx) >= 1400
    assert len(idx.groups) < len(idx)  # contrafacts / blues grouped

    # Transposition round-trip
    entry = idx.songs[0]
    t5 = transposed_slots(entry, 5)
    t12 = transposed_slots(entry, 12)
    assert list(t12) == list(entry.slots)
    assert all(transpose_chord_id(int(c), 5) == int(tc) for c, tc in zip(entry.slots, t5))

    # Optional disk cache under caller-given path
    cache = tmp_path / "idx.pkl"
    idx2 = Index.build(songs[:40], cache_path=cache)
    assert cache.exists()
    idx3 = Index.build(songs[:40], cache_path=cache)
    assert len(idx3) == len(idx2) == 40
    assert idx3.songs[0].song_id == idx2.songs[0].song_id


def _feed_with_bars(rec: Recogniser, events: list[tuple[float, bytes]], bar_lines: list[tuple[float, int, float, int]]) -> None:
    """Interleave bar() hints and feed() calls in chronological order."""
    bi = 0
    for t, raw in events:
        while bi < len(bar_lines) and bar_lines[bi][0] <= t:
            t_bar, _, spb, meter = bar_lines[bi]
            rec.bar(t_bar, spb, meter)
            bi += 1
        rec.feed(t, raw)
    rec.flush()


def test_clean_known_tune_locks_song_key_position(songbook) -> None:
    _, by_id, idx = songbook
    sid = "satin-doll"
    assert sid in by_id
    shift = 3
    events, _ = simulate_song(
        by_id[sid], seed=42, difficulty="clean", start_bar=0, shift=shift, bpm=120.0, n_bars=16
    )
    rec = Recogniser(idx)
    for t, raw in events:
        rec.feed(t, raw)
    rec.flush()
    g = rec.guess()
    assert g.status in ("song", "located")
    assert g.candidates
    assert g.candidates[0].song_id == sid
    assert g.candidates[0].key == idx.key_for(idx.by_id[sid].idx, shift)
    assert g.confidence["song"] >= 0.85
    assert g.confidence["key"] >= 0.85


def test_contrafacts_yield_ambiguous_never_single_lock(songbook) -> None:
    _, by_id, idx = songbook
    # Pick a duplicate group with >= 2 songs (e.g., blues or contrafacts)
    dup_gid = next(g for g, members in idx.groups.items() if len(members) >= 2)
    members = idx.groups[dup_gid]
    member_ids = {idx.songs[m].song_id for m in members}
    sid = idx.songs[members[0]].song_id

    events, bar_lines = simulate_song(
        by_id[sid], seed=7, difficulty="clean", start_bar=0, shift=2, bpm=120.0, n_bars=16
    )
    rec = Recogniser(idx)
    _feed_with_bars(rec, events, bar_lines)
    g = rec.guess()
    # Must NEVER produce a confident single-song lock ('song' or 'located') for a duplicate group
    assert g.status not in ("song", "located")
    if g.status == "ambiguous":
        assert set(g.same_as) == member_ids


def test_aaba_start_song_yes_position_ambiguous() -> None:
    # Synthetic AABA tune where all three A sections (bars 0-7, 8-15, 24-31) are identical
    a_sec = ["Cmaj7", "Am7", "Dm7", "G7", "Em7", "A7", "Dm7", "G7"]
    b_sec = ["Fmaj7", "Fm7", "Em7", "A7", "D7", "D7", "Dm7", "G7"]
    aaba_song = {
        "id": "test-aaba",
        "title": "Test AABA",
        "key": "C",
        "minor": False,
        "meter": 4,
        "intro": 0,
        "bars": a_sec + a_sec + b_sec + a_sec,
    }
    other_song = {
        "id": "test-other",
        "title": "Test Other",
        "key": "F",
        "minor": False,
        "meter": 4,
        "intro": 0,
        "bars": ["Fmaj7", "Gm7", "C7", "Fmaj7", "Bbmaj7", "Bbm7", "Am7", "D7"] * 2,
    }
    idx = Index.build([aaba_song, other_song])
    events, bar_lines = simulate_song(
        aaba_song, seed=11, difficulty="clean", start_bar=0, shift=0, bpm=120.0, n_bars=8
    )
    rec = Recogniser(idx)
    _feed_with_bars(rec, events, bar_lines)
    g = rec.guess()
    assert g.candidates and g.candidates[0].song_id == "test-aaba"
    # Position must be ambiguous across the repeated A sections (bars 7, 15, 31)
    assert g.status != "located"
    assert len(g.candidates[0].bars) >= 2
    assert g.confidence["position"] < 0.70


def test_negatives_stay_unknown(songbook) -> None:
    _, _, idx = songbook
    # Random progressions
    for seed in (101, 102, 103):
        rec = Recogniser(idx)
        for t, raw in simulate_random_progression(seed=seed, n_bars=16, difficulty="normal"):
            rec.feed(t, raw)
        rec.flush()
        assert rec.guess().status in ("unknown", "listening")

    # Free noodling / scales
    for seed in (201, 202, 203):
        rec = Recogniser(idx)
        for t, raw in simulate_free_noodling(seed=seed, duration_s=20.0):
            rec.feed(t, raw)
        rec.flush()
        assert rec.guess().status in ("unknown", "listening")

    # The Vigilante real take (not in the songbook)
    if DEFAULT_TAKE.exists():
        vig_events = take_to_midi_events(load_take(DEFAULT_TAKE), bpm=140.0)
        chunk = [(t - 10.0, raw) for t, raw in vig_events if 10.0 <= t < 35.0]
        rec = Recogniser(idx)
        for t, raw in chunk:
            rec.feed(t, raw)
        rec.flush()
        assert rec.guess().status in ("unknown", "listening")


def test_new_tune_after_silence(songbook) -> None:
    _, by_id, idx = songbook
    s1 = by_id["autumn-leaves"]
    s2 = by_id["satin-doll"]
    ev1, _ = simulate_song(s1, seed=1, difficulty="clean", start_bar=0, shift=0, bpm=120.0, n_bars=12)
    ev2, _ = simulate_song(s2, seed=42, difficulty="clean", start_bar=0, shift=3, bpm=120.0, n_bars=16)

    rec = Recogniser(idx)
    for t, raw in ev1:
        rec.feed(t, raw)
    t_gap = (ev1[-1][0] if ev1 else 0.0) + 6.0  # 6s silence > SILENCE_GAP_S
    for t, raw in ev2:
        rec.feed(t_gap + t, raw)
    rec.flush()
    g = rec.guess()
    assert g.candidates
    assert g.candidates[0].song_id == "satin-doll"


def test_long_run_bounded_memory_and_let_go(songbook) -> None:
    _, by_id, idx = songbook
    rec = Recogniser(idx)
    # Simulate 2 hours of playing (7200s) in fast-forward
    t = 0.0
    for i in range(4000):
        pitch = 48 + (i % 24)
        rec.feed(t, bytes([0x90, pitch, 80]))
        rec.feed(t + 0.15, bytes([0x80, pitch, 0]))
        t += 0.25
        if i % 500 == 0:
            rec.guess()
    assert len(rec._segments) <= MAX_WINDOW_SEGS
    assert len(rec._evidence._held) == 0

    # Test unplug / let_go and CC 123 all-notes-off
    rec.feed(t + 0.1, bytes([0x90, 60, 90]))
    rec.feed(t + 0.1, bytes([0xB0, 64, 127]))
    assert len(rec._evidence._held) == 1
    rec.let_go(t + 0.2)
    assert len(rec._evidence._held) == 0
    assert len(rec._evidence._ringing) == 0
    rec.feed(t + 0.3, bytes([0x90, 64, 90]))
    rec.feed(t + 0.4, bytes([0xB0, 123, 0]))
    assert len(rec._evidence._held) == 0


def test_streaming_equals_batch_and_json_output(songbook) -> None:
    _, by_id, idx = songbook
    events, _ = simulate_song(by_id["autumn-leaves"], seed=99, difficulty="clean", n_bars=12)

    r_stream = Recogniser(idx)
    for i, (t, raw) in enumerate(events):
        r_stream.feed(t, raw)
        if i % 10 == 0:
            r_stream.guess()
    r_stream.flush()
    g_stream = r_stream.guess()

    r_batch = Recogniser(idx)
    for t, raw in events:
        r_batch.feed(t, raw)
    r_batch.flush()
    g_batch = r_batch.guess()

    assert g_stream.as_dict() == g_batch.as_dict()
    encoded = json.dumps(g_stream.as_dict())
    decoded = json.loads(encoded)
    assert decoded["status"] == g_stream.status
    assert set(decoded["confidence"].keys()) == {"song", "key", "position", "pulse"}


def test_held_out_precision_gate(songbook) -> None:
    """Small deterministic held-out precision gate: >= 95% precision on accepted locks."""
    _, by_id, idx = songbook
    _, _, test_g = split_groups(idx)
    accepted = 0
    correct = 0
    for i, g in enumerate(test_g[:20]):
        entry = idx.songs[idx.groups[g][0]]
        events, _ = simulate_song(
            by_id[entry.song_id], seed=9000 + i, difficulty="clean", start_bar=0, shift=i % 12, n_bars=16
        )
        rec = Recogniser(idx)
        for t, raw in events:
            rec.feed(t, raw)
        rec.flush()
        guess = rec.guess()
        if guess.status in ("song", "located"):
            accepted += 1
            true_group_ids = {idx.songs[m].song_id for m in idx.group_members(entry.idx)}
            if guess.candidates and guess.candidates[0].song_id in true_group_ids:
                correct += 1
    if accepted > 0:
        assert correct / accepted >= 0.95
