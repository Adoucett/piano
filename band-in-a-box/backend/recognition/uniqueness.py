"""Uniqueness analysis of the entire chord-chart songbook under ideal chord observations.

Run::

    .venv/bin/python -m backend.recognition.uniqueness

For every playable starting bar in every tune (1,460 tunes, unrolled forms with
chorus wrap-around to ``intro``) and all 12 transpositions, tests window lengths
W in (2, 4, 8, 12, 16, 24, 32) bars and reports:
- Share of windows giving a unique SONG (counting duplicate groups as separate AND as one)
- Share of windows giving a unique LOCATION (song + bar)
- Share of windows giving a unique LOCATION modulo identical repeated sections
- Share of TUNES with at least one unique window / with ALL windows unique
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from ..bandbox.songs import Library
from .chords import N_QUAL, transpose_chord_id
from .index import Index, SongEntry

WINDOWS = (2, 4, 8, 12, 16, 24, 32)


@dataclass(frozen=True)
class WindowStats:
    w: int
    total_windows: int
    unique_song_sep: float        # duplicate songs counted as separate
    unique_song_grouped: float    # duplicate/contrafact groups counted as one
    unique_loc_exact: float       # unique (song, bar)
    unique_loc_mod_rep: float     # unique (song, bar) modulo identical repeated sections
    tunes_any_unique: float       # share of tunes with >= 1 unique window (grouped)
    tunes_all_unique: float       # share of tunes with ALL windows unique (grouped)


def _window_signature(entry: SongEntry, start_bar: int, w: int) -> tuple:
    """Transposition-invariant signature of ``w`` bars starting at ``start_bar``.

    Wraps around the chorus (back to ``entry.intro_bar``) just as a live band does.
    Normalizing by the first chord's root is exact over all 12 transpositions
    (every transposition of a window maps to the exact same canonical signature).
    """
    n = entry.n_bars
    intro = entry.intro_bar
    bars = []
    b = start_bar
    for _ in range(w):
        bars.append(entry.bar_chords[b])
        b += 1
        if b >= n:
            b = intro
    first_root = bars[0][0] // N_QUAL
    shift = (-first_root) % 12
    return tuple(tuple(transpose_chord_id(c, shift) for c in bar) for bar in bars)


def analyze_uniqueness(index: Index, windows: tuple[int, ...] = WINDOWS) -> list[WindowStats]:
    """Compute exact uniqueness statistics across the entire catalogue."""
    results: list[WindowStats] = []
    n_tunes = len(index.songs)

    for w in windows:
        # Map canonical window signature -> list of (song_idx, group_id, start_bar)
        sig_hits: dict[tuple, list[tuple[int, int, int]]] = defaultdict(list)
        total_windows = 0
        for entry in index.songs:
            for b in range(entry.n_bars):
                sig = _window_signature(entry, b, w)
                sig_hits[sig].append((entry.idx, entry.group_id, b))
                total_windows += 1

        u_song_sep = 0
        u_song_grp = 0
        u_loc_exact = 0
        u_loc_mod_rep = 0
        tune_unique_count = [0] * n_tunes

        for hits in sig_hits.values():
            song_ids = {s for s, _, _ in hits}
            group_ids = {g for _, g, _ in hits}
            k = len(hits)

            if len(song_ids) == 1:
                u_song_sep += k
            if len(group_ids) == 1:
                u_song_grp += k
                for s, _, _ in hits:
                    tune_unique_count[s] += 1
            if k == 1:
                u_loc_exact += 1
                u_loc_mod_rep += 1
            elif len(song_ids) == 1:
                # Same song, multiple bars: check if all bars are in the same repeat-equivalence class
                s_idx = next(iter(song_ids))
                entry = index.songs[s_idx]
                equiv_classes = {entry.bar_equiv[b] for _, _, b in hits}
                if len(equiv_classes) == 1:
                    u_loc_mod_rep += k

        tunes_any = sum(1 for c in tune_unique_count if c > 0)
        tunes_all = sum(1 for s, c in enumerate(tune_unique_count) if c == index.songs[s].n_bars)

        results.append(
            WindowStats(
                w=w,
                total_windows=total_windows,
                unique_song_sep=u_song_sep / total_windows,
                unique_song_grouped=u_song_grp / total_windows,
                unique_loc_exact=u_loc_exact / total_windows,
                unique_loc_mod_rep=u_loc_mod_rep / total_windows,
                tunes_any_unique=tunes_any / n_tunes,
                tunes_all_unique=tunes_all / n_tunes,
            )
        )
    return results


def format_table(stats: list[WindowStats], n_tunes: int, n_groups: int) -> str:
    lines = [
        f"Songbook uniqueness ({n_tunes} tunes, {n_groups} distinct chord-form groups, {stats[0].total_windows} starting bars x 12 keys):",
        "",
        "| Window | Win: Song (sep) | Win: Song (grp) | Win: Loc (exact) | Win: Loc (mod rep) | Tunes: >=1 uniq | Tunes: ALL uniq |",
        "|-------:|----------------:|----------------:|-----------------:|-------------------:|----------------:|----------------:|",
    ]
    for s in stats:
        lines.append(
            f"| {s.w:2d} bar | {100*s.unique_song_sep:14.2f}% | {100*s.unique_song_grouped:14.2f}% | "
            f"{100*s.unique_loc_exact:15.2f}% | {100*s.unique_loc_mod_rep:17.2f}% | "
            f"{100*s.tunes_any_unique:14.2f}% | {100*s.tunes_all_unique:14.2f}% |"
        )
    return "\n".join(lines)


def main() -> None:
    lib = Library()
    songs = [lib.get(row[0]) for row in lib.index()]
    index = Index.build(songs)
    stats = analyze_uniqueness(index)
    print(format_table(stats, len(index.songs), len(index.groups)))


if __name__ == "__main__":
    main()
