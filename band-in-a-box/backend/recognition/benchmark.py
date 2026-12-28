"""Benchmark suite for offline tune recognition.

Run::

    .venv/bin/python -m backend.recognition.benchmark --quick
    .venv/bin/python -m backend.recognition.benchmark

Splits the 1,460-tune catalogue into fixed-seed train / val / test sets by
WHOLE duplicate/contrafact group (no tune or its contrafacts ever cross splits).
All charts remain in the searchable catalogue for positive evaluation; for
negative set (a) leave-out tunes and all their duplicates are removed from the
catalogue.
"""
from __future__ import annotations

import argparse
import os
import random
import statistics
import time
import tracemalloc
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from typing import Any

from ..bandbox.songs import Library
from ..live_band import DEFAULT_TAKE
from ..midi.simulated_player import load_take
from .index import Index
from .recogniser import Recogniser
from .simulate import (
    simulate_free_noodling,
    simulate_random_progression,
    simulate_song,
    take_to_midi_events,
)

SPLIT_SEED = 20261228


def split_groups(index: Index, seed: int = SPLIT_SEED) -> tuple[list[int], list[int], list[int]]:
    """Split group IDs into (train, val, test) = (60%, 20%, 20%) deterministically."""
    gids = sorted(index.groups.keys())
    rng = random.Random(seed)
    rng.shuffle(gids)
    n = len(gids)
    n_train = int(0.60 * n)
    n_val = int(0.20 * n)
    return gids[:n_train], gids[n_train : n_train + n_val], gids[n_train + n_val :]


# Worker globals for fast multiprocessing without re-pickling Index per task
_G_INDEX: Index | None = None
_G_SONGS: dict[str, dict] = {}


def _init_worker(index: Index, songs_by_id: dict[str, dict]) -> None:
    global _G_INDEX, _G_SONGS
    _G_INDEX = index
    _G_SONGS = songs_by_id


@dataclass
class TrialResult:
    difficulty: str
    accepted: bool          # locked to 'song' or 'located' (not 'ambiguous' for single-song precision)
    locked_any: bool        # locked to 'song', 'located', or 'ambiguous'
    correct_song: bool      # accepted lock matches true song (or true group for ambiguous)
    top1: bool
    top3: bool
    top5: bool
    correct_key: bool
    bars_to_song: int | None
    bars_to_loc: int | None
    pos_err_bars: int | None
    pos_mod_rep_ok: bool | None
    latencies_ms: list[float]


def _run_positive_trial(args: tuple[str, str, int, int, int, int]) -> TrialResult:
    song_id, difficulty, seed, start_bar, shift, n_bars = args
    assert _G_INDEX is not None
    song = _G_SONGS[song_id]
    entry = _G_INDEX.by_id[song_id]
    events, bar_lines = simulate_song(
        song, seed=seed, difficulty=difficulty, start_bar=start_bar, shift=shift, n_bars=n_bars
    )

    rec = Recogniser(_G_INDEX)
    ev_i = 0
    bars_to_song: int | None = None
    bars_to_loc: int | None = None
    latencies_ms: list[float] = []

    for b_step, (t_bar, true_bar, spb, meter) in enumerate(bar_lines):
        t_next = bar_lines[b_step + 1][0] if b_step + 1 < len(bar_lines) else float("inf")
        while ev_i < len(events) and events[ev_i][0] < t_next:
            t_ev, raw = events[ev_i]
            t0 = time.perf_counter()
            rec.feed(t_ev, raw)
            dt_ms = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(dt_ms)
            ev_i += 1
        t0 = time.perf_counter()
        g = rec.guess()
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        if bars_to_song is None and g.status in ("song", "located", "ambiguous"):
            bars_to_song = b_step + 1
        if bars_to_loc is None and g.status == "located":
            bars_to_loc = b_step + 1

    rec.flush()
    g = rec.guess()
    true_group_ids = {_G_INDEX.songs[m].song_id for m in _G_INDEX.group_members(entry.idx)}
    cand_ids = [c.song_id for c in g.candidates]
    top1 = bool(cand_ids and cand_ids[0] in true_group_ids)
    top3 = any(cid in true_group_ids for cid in cand_ids[:3])
    top5 = any(cid in true_group_ids for cid in cand_ids[:5])

    accepted = g.status in ("song", "located")
    locked_any = g.status in ("song", "located", "ambiguous")
    correct_song = top1 if locked_any else False

    correct_key = False
    if top1 and g.candidates:
        c0 = g.candidates[0]
        # Compare transposed key name (handles contrafact shift offset cleanly)
        correct_key = c0.key == _G_INDEX.key_for(entry.idx, shift)

    pos_err_bars: int | None = None
    pos_mod_rep_ok: bool | None = None
    if top1 and g.candidates and g.candidates[0].bars:
        true_end_bar = bar_lines[-1][1]
        pred_bar = g.candidates[0].bars[0]
        n = entry.n_bars
        d = abs(pred_bar - true_end_bar)
        pos_err_bars = min(d, n - d)
        equiv = set(entry.bar_equiv[true_end_bar])
        # Modulo repeated sections (within +-1 bar tolerance)
        pos_mod_rep_ok = any(min(abs(pred_bar - eb), n - abs(pred_bar - eb)) <= 1 for eb in equiv)

    return TrialResult(
        difficulty=difficulty,
        accepted=accepted,
        locked_any=locked_any,
        correct_song=correct_song,
        top1=top1,
        top3=top3,
        top5=top5,
        correct_key=correct_key,
        bars_to_song=bars_to_song,
        bars_to_loc=bars_to_loc,
        pos_err_bars=pos_err_bars,
        pos_mod_rep_ok=pos_mod_rep_ok,
        latencies_ms=latencies_ms,
    )


def _run_negative_events(events: list[tuple[float, bytes]]) -> bool:
    """Return True if the recogniser produced a false positive lock ('song'|'located'|'ambiguous')."""
    assert _G_INDEX is not None
    rec = Recogniser(_G_INDEX)
    for t_ev, raw in events:
        rec.feed(t_ev, raw)
    rec.flush()
    g = rec.guess()
    return g.status in ("song", "located", "ambiguous")


def _run_neg_task(args: tuple[str, int]) -> tuple[str, bool]:
    kind, seed = args
    if kind == "random_prog":
        ev = simulate_random_progression(seed=seed, n_bars=16, difficulty="normal")
    elif kind == "noodling":
        ev = simulate_free_noodling(seed=seed, duration_s=24.0)
    else:
        raise ValueError(kind)
    return kind, _run_negative_events(ev)


def _summarize_difficulty(results: list[TrialResult]) -> dict[str, Any]:
    n = len(results)
    if n == 0:
        return {}
    acc = [r for r in results if r.accepted]
    locked = [r for r in results if r.locked_any]
    prec_acc = (sum(1 for r in acc if r.correct_song) / len(acc)) if acc else 1.0
    prec_any = (sum(1 for r in locked if r.correct_song) / len(locked)) if locked else 1.0
    bts = sorted(r.bars_to_song for r in results if r.bars_to_song is not None)
    btl = sorted(r.bars_to_loc for r in results if r.bars_to_loc is not None)
    pos_errs = [r.pos_err_bars for r in results if r.pos_err_bars is not None]
    pos_mod = [r.pos_mod_rep_ok for r in results if r.pos_mod_rep_ok is not None]
    key_ok = [r.correct_key for r in results if r.top1]

    def pct(xs: list[int], q: float) -> float | None:
        if not xs:
            return None
        return float(xs[min(len(xs) - 1, int(q * len(xs)))])

    return {
        "n": n,
        "coverage_locked": len(locked) / n,
        "coverage_song_lock": len(acc) / n,
        "abstention": 1.0 - len(locked) / n,
        "precision_song_lock": prec_acc,
        "precision_any_lock": prec_any,
        "top1": sum(r.top1 for r in results) / n,
        "top3": sum(r.top3 for r in results) / n,
        "top5": sum(r.top5 for r in results) / n,
        "key_acc_given_top1": (sum(key_ok) / len(key_ok)) if key_ok else 0.0,
        "bars_to_song_p50": pct(bts, 0.50),
        "bars_to_song_p90": pct(bts, 0.90),
        "bars_to_loc_p50": pct(btl, 0.50),
        "bars_to_loc_p90": pct(btl, 0.90),
        "pos_err_mean": statistics.mean(pos_errs) if pos_errs else None,
        "pos_mod_rep_acc": (sum(pos_mod) / len(pos_mod)) if pos_mod else None,
    }


def run_benchmark(quick: bool = False) -> dict[str, Any]:
    t_wall0 = time.perf_counter()
    lib = Library()
    songs = [lib.get(row[0]) for row in lib.index()]
    songs_by_id = {s["id"]: s for s in songs}

    # Measure indexing time & memory
    tracemalloc.start()
    t_idx0 = time.perf_counter()
    index = Index.build(songs)
    idx_time_s = time.perf_counter() - t_idx0
    _, peak_mem = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    train_g, val_g, test_g = split_groups(index)
    # Use held-out TEST groups only for reported metrics
    rng = random.Random(SPLIT_SEED + 1)
    test_song_ids = [index.songs[index.groups[g][0]].song_id for g in test_g]
    if quick:
        test_song_ids = test_song_ids[:25]
        n_neg_each = 15
        n_leaveout = 15
    else:
        test_song_ids = test_song_ids[:120]
        n_neg_each = 40
        n_leaveout = 40

    # Build positive tasks across clean / normal / hard
    pos_tasks: list[tuple[str, str, int, int, int, int]] = []
    for diff in ("clean", "normal", "hard"):
        for i, sid in enumerate(test_song_ids):
            entry = index.by_id[sid]
            start_bar = rng.randrange(entry.n_bars)
            shift = rng.randrange(12)
            seed = SPLIT_SEED + hash((diff, sid)) % 100000 + i
            pos_tasks.append((sid, diff, seed, start_bar, shift, 16))

    neg_tasks: list[tuple[str, int]] = []
    for i in range(n_neg_each):
        neg_tasks.append(("random_prog", 50000 + i))
        neg_tasks.append(("noodling", 60000 + i))

    workers = max(1, min(os.cpu_count() or 4, 8))
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker, initargs=(index, songs_by_id)) as ex:
        pos_results = list(ex.map(_run_positive_trial, pos_tasks))
        neg_results = list(ex.map(_run_neg_task, neg_tasks))

    # Negative set (a): leave-out tunes (remove test subset + all their duplicates from catalogue)
    leaveout_gids = set(test_g[:n_leaveout])
    kept_songs = [s for s in songs if index.by_id[s["id"]].group_id not in leaveout_gids]
    lo_index = Index.build(kept_songs)
    lo_fp = 0
    for i, g in enumerate(test_g[:n_leaveout]):
        sid = index.songs[index.groups[g][0]].song_id
        ev, _ = simulate_song(songs_by_id[sid], seed=70000 + i, difficulty="normal", n_bars=16)
        rec = Recogniser(lo_index)
        for t_ev, raw in ev:
            rec.feed(t_ev, raw)
        rec.flush()
        if rec.guess().status in ("song", "located", "ambiguous"):
            lo_fp += 1

    # Negative set (d): The Vigilante take (not in the songbook)
    vig_fp = 0
    vig_windows = 0
    if DEFAULT_TAKE.exists():
        vig_notes = load_take(DEFAULT_TAKE)
        vig_events = take_to_midi_events(vig_notes, bpm=140.0)
        # Test 5 non-overlapping 25-second windows of The Vigilante
        for w_idx in range(5):
            t_start = 10.0 + w_idx * 25.0
            t_end = t_start + 25.0
            chunk = [(t - t_start, raw) for t, raw in vig_events if t_start <= t < t_end]
            if len(chunk) < 20:
                continue
            vig_windows += 1
            rec = Recogniser(index)
            for t_ev, raw in chunk:
                rec.feed(t_ev, raw)
            rec.flush()
            if rec.guess().status in ("song", "located", "ambiguous"):
                vig_fp += 1

    by_diff: dict[str, Any] = {}
    all_lat: list[float] = []
    for diff in ("clean", "normal", "hard"):
        sub = [r for r in pos_results if r.difficulty == diff]
        by_diff[diff] = _summarize_difficulty(sub)
        for r in sub:
            all_lat.extend(r.latencies_ms)

    all_lat.sort()
    lat_p50 = all_lat[int(0.50 * len(all_lat))] if all_lat else 0.0
    lat_p95 = all_lat[int(0.95 * len(all_lat))] if all_lat else 0.0
    lat_max = all_lat[-1] if all_lat else 0.0

    neg_rand = [fp for k, fp in neg_results if k == "random_prog"]
    neg_nood = [fp for k, fp in neg_results if k == "noodling"]

    return {
        "quick": quick,
        "wall_s": time.perf_counter() - t_wall0,
        "index_time_s": idx_time_s,
        "index_peak_mb": peak_mem / (1024 * 1024),
        "split_groups": {"train": len(train_g), "val": len(val_g), "test": len(test_g)},
        "by_difficulty": by_diff,
        "negatives": {
            "leave_out_fpr": lo_fp / max(1, n_leaveout),
            "leave_out_n": n_leaveout,
            "random_prog_fpr": sum(neg_rand) / max(1, len(neg_rand)),
            "random_prog_n": len(neg_rand),
            "noodling_fpr": sum(neg_nood) / max(1, len(neg_nood)),
            "noodling_n": len(neg_nood),
            "vigilante_fpr": vig_fp / max(1, vig_windows),
            "vigilante_n": vig_windows,
        },
        "latency_ms": {"p50": lat_p50, "p95": lat_p95, "max": lat_max, "n": len(all_lat)},
    }


def print_report(res: dict[str, Any]) -> None:
    print(f"Benchmark ({'QUICK' if res['quick'] else 'FULL'}) finished in {res['wall_s']:.2f} s")
    print(f"Index build: {res['index_time_s']:.2f} s, peak traced memory: {res['index_peak_mb']:.1f} MB")
    lat = res["latency_ms"]
    print(f"Update latency ({lat['n']} calls): p50={lat['p50']:.3f} ms, p95={lat['p95']:.3f} ms, max={lat['max']:.2f} ms")
    print()
    print("| Diff   | N   | Prec(lock) | Cov(lock) | Abstain | Top-1  | Top-3  | Top-5  | Key|T1 | Bars->Song p50/p90 | PosErr | Pos(mod rep) |")
    print("|--------|----:|-----------:|----------:|--------:|-------:|-------:|-------:|-------:|-------------------:|-------:|-------------:|")
    for diff in ("clean", "normal", "hard"):
        m = res["by_difficulty"][diff]
        bts = f"{m['bars_to_song_p50']:.0f}/{m['bars_to_song_p90']:.0f}" if m["bars_to_song_p50"] is not None else "-"
        pe = f"{m['pos_err_mean']:.2f}" if m["pos_err_mean"] is not None else "-"
        pm = f"{100*m['pos_mod_rep_acc']:.1f}%" if m["pos_mod_rep_acc"] is not None else "-"
        print(
            f"| {diff:6s} | {m['n']:3d} | {100*m['precision_song_lock']:9.1f}% | {100*m['coverage_locked']:8.1f}% | "
            f"{100*m['abstention']:6.1f}% | {100*m['top1']:5.1f}% | {100*m['top3']:5.1f}% | {100*m['top5']:5.1f}% | "
            f"{100*m['key_acc_given_top1']:5.1f}% | {bts:>18s} | {pe:>6s} | {pm:>12s} |"
        )
    print()
    neg = res["negatives"]
    print("Negative sets (False Positive Rate):")
    print(f"  (a) Leave-out tunes:     {100*neg['leave_out_fpr']:.1f}% (n={neg['leave_out_n']})")
    print(f"  (b) Random progressions: {100*neg['random_prog_fpr']:.1f}% (n={neg['random_prog_n']})")
    print(f"  (c) Free noodling:       {100*neg['noodling_fpr']:.1f}% (n={neg['noodling_n']})")
    print(f"  (d) The Vigilante take:  {100*neg['vigilante_fpr']:.1f}% (n={neg['vigilante_n']} windows)")


def main() -> None:
    ap = argparse.ArgumentParser(description="Benchmark offline tune recognition")
    ap.add_argument("--quick", action="store_true", help="Fast smoke benchmark (<= 20 s)")
    args = ap.parse_args()
    res = run_benchmark(quick=args.quick)
    print_report(res)


if __name__ == "__main__":
    main()
