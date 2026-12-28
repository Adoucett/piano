"""Key-independent songbook index with duplicate/contrafact grouping and n-gram lookup.

Each song's unrolled form (from ``Library.get(id)``) is compiled into:
- ``bar_chords``: list of canonical chord IDs per bar (for uniqueness analysis & bar mapping)
- ``slots``: flattened chord sequence of length ``N`` with ``slot_bar[i]`` giving its bar index
- ``intro_slot``: slot index where chorus repeats wrap back to
- ``group_id``: equivalence class of chord-for-chord indistinguishable tunes (contrafacts, blues)
- ``repeat_map``: equivalence classes of identical repeated sections within the tune (e.g. AABA)

For fast online shortlisting, transposition-invariant trigrams of distinct chords
are indexed into ``trigrams[(d1, d2, q0, q1, q2)] -> list[(song_idx, slot_idx, root0)]``.
"""
from __future__ import annotations

import pickle
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import numpy as np

from ..bandbox.songs import key_name, pc
from .chords import N_QUAL, TRANSPOSE_TABLE, split_chord_id, symbol_to_chord_id, transpose_chord_id

INDEX_VERSION = 1


@dataclass(frozen=True)
class SongEntry:
    idx: int
    song_id: str
    title: str
    key: str
    minor: bool
    meter: int
    n_bars: int
    intro_bar: int
    bar_chords: tuple[tuple[int, ...], ...]   # chord IDs per bar
    slots: np.ndarray                         # int16[n_slots] canonical chord IDs
    slot_bar: np.ndarray                      # int16[n_slots] bar index of each slot
    intro_slot: int                           # slot index where chorus repeats start
    group_id: int                             # duplicate / contrafact group ID
    bar_equiv: tuple[tuple[int, ...], ...]    # for each bar, equivalent bars in identical sections


def _canonical_form_signature(bar_chords: tuple[tuple[int, ...], ...], intro_bar: int) -> tuple:
    """Transposition-invariant signature of a song's chorus for exact duplicate detection.

    Two tunes with the same chorus chord-for-chord (up to transposition) get the
    same signature. We normalize by transposing so the first chord's root is 0.
    """
    chorus = bar_chords[intro_bar:] if intro_bar < len(bar_chords) else bar_chords
    if not chorus:
        return ()
    first_root = chorus[0][0] // N_QUAL
    shift = (-first_root) % 12
    return tuple(tuple(transpose_chord_id(c, shift) for c in bar) for bar in chorus)


def _find_bar_equivalences(bar_chords: tuple[tuple[int, ...], ...], min_section: int = 4) -> tuple[tuple[int, ...], ...]:
    """Identify bars that belong to identical repeated sections (e.g. A in AABA).

    Two bars ``i`` and ``j`` are marked equivalent if they sit at the same offset
    inside identical sections of length >= ``min_section`` bars.
    """
    n = len(bar_chords)
    equiv: list[set[int]] = [{i} for i in range(n)]
    if n < 2 * min_section:
        return tuple((i,) for i in range(n))

    # Find matching blocks of length >= min_section
    for i in range(n - min_section + 1):
        for j in range(i + min_section, n - min_section + 1):
            # Check if a maximal match starts here (or extends)
            if i > 0 and j > 0 and bar_chords[i - 1] == bar_chords[j - 1]:
                continue
            k = 0
            while i + k < j and j + k < n and bar_chords[i + k] == bar_chords[j + k]:
                k += 1
            if k >= min_section:
                for off in range(k):
                    equiv[i + off].add(j + off)
                    equiv[j + off].add(i + off)

    # Transitive closure
    changed = True
    while changed:
        changed = False
        for i in range(n):
            merged = set(equiv[i])
            for j in list(equiv[i]):
                merged |= equiv[j]
            if len(merged) > len(equiv[i]):
                equiv[i] = merged
                changed = True

    return tuple(tuple(sorted(s)) for s in equiv)


class Index:
    """Key-independent searchable index of the chord-chart songbook."""

    def __init__(
        self,
        songs: list[SongEntry],
        groups: dict[int, tuple[int, ...]],
        trigrams: dict[tuple[int, int, int, int, int], list[tuple[int, int, int]]],
        bigrams: dict[tuple[int, int, int], list[tuple[int, int, int]]],
    ) -> None:
        self.songs = songs
        self.by_id: dict[str, SongEntry] = {s.song_id: s for s in songs}
        self.groups = groups
        self.trigrams = trigrams
        self.bigrams = bigrams

    def __len__(self) -> int:
        return len(self.songs)

    def group_members(self, song_idx: int) -> tuple[int, ...]:
        return self.groups[self.songs[song_idx].group_id]

    def key_for(self, song_idx: int, shift: int) -> str:
        s = self.songs[song_idx]
        tonic = key_name(pc(s.key) + shift, s.minor)
        return tonic + ("m" if s.minor else "")

    @classmethod
    def build(cls, songs: Iterable[dict], cache_path: Path | str | None = None) -> "Index":
        """Build an Index from song dicts (as returned by ``Library.get(id)``).

        If ``cache_path`` is given and exists with matching version and song count,
        loads from it; otherwise builds and writes the cache there.
        """
        song_list = list(songs)
        if cache_path is not None:
            cp = Path(cache_path)
            if cp.exists():
                try:
                    data = pickle.loads(cp.read_bytes())
                    if data.get("version") == INDEX_VERSION and len(data.get("songs", ())) == len(song_list):
                        return cls(data["songs"], data["groups"], data["trigrams"], data["bigrams"])
                except Exception:
                    pass

        # 1. Compile each song's bars and chord slots
        raw_entries: list[tuple[dict, tuple[tuple[int, ...], ...], list[int], list[int], int]] = []
        sig_to_group: dict[tuple, int] = {}
        group_members: dict[int, list[int]] = defaultdict(list)

        for song in song_list:
            bars_raw = song.get("bars") or []
            if not bars_raw:
                continue
            bar_chords_list: list[tuple[int, ...]] = []
            slots: list[int] = []
            slot_bar: list[int] = []
            last_cid = 0
            for b_idx, bar_str in enumerate(bars_raw):
                cids = [c for sym in bar_str.split() if (c := symbol_to_chord_id(sym)) is not None]
                if not cids:
                    cids = [last_cid]
                last_cid = cids[-1]
                bar_chords_list.append(tuple(cids))
                for c in cids:
                    slots.append(c)
                    slot_bar.append(b_idx)

            intro_bar = min(int(song.get("intro") or 0), max(0, len(bar_chords_list) - 1))
            intro_slot = next((i for i, b in enumerate(slot_bar) if b >= intro_bar), 0)
            bar_chords = tuple(bar_chords_list)
            raw_entries.append((song, bar_chords, slots, slot_bar, intro_slot))

        entries: list[SongEntry] = []
        for idx, (song, bar_chords, slots, slot_bar, intro_slot) in enumerate(raw_entries):
            intro_bar = min(int(song.get("intro") or 0), max(0, len(bar_chords) - 1))
            sig = _canonical_form_signature(bar_chords, intro_bar)
            gid = sig_to_group.setdefault(sig, len(sig_to_group))
            group_members[gid].append(idx)
            entries.append(
                SongEntry(
                    idx=idx,
                    song_id=str(song["id"]),
                    title=str(song.get("title") or song["id"]),
                    key=str(song.get("key") or "C"),
                    minor=bool(song.get("minor")),
                    meter=int(song.get("meter") or 4),
                    n_bars=len(bar_chords),
                    intro_bar=intro_bar,
                    bar_chords=bar_chords,
                    slots=np.array(slots, dtype=np.int16),
                    slot_bar=np.array(slot_bar, dtype=np.int16),
                    intro_slot=intro_slot,
                    group_id=gid,
                    bar_equiv=_find_bar_equivalences(bar_chords),
                )
            )

        groups = {gid: tuple(members) for gid, members in group_members.items()}

        # 2. Build transposition-invariant trigram & bigram indices over distinct-chord runs
        trigrams: dict[tuple[int, int, int, int, int], list[tuple[int, int, int]]] = defaultdict(list)
        bigrams: dict[tuple[int, int, int], list[tuple[int, int, int]]] = defaultdict(list)

        for entry in entries:
            # Collapse consecutive identical chords, keeping their first slot index,
            # and wrap around the chorus so transitions across the form boundary are indexed.
            n = len(entry.slots)
            if n == 0:
                continue
            # Build run-length collapsed sequence + 2 wrapped chords from chorus start
            seq: list[tuple[int, int]] = []  # (chord_id, slot_idx)
            for i in range(n):
                c = int(entry.slots[i])
                if not seq or seq[-1][0] != c:
                    seq.append((c, i))
            # Wrap 2 distinct chords from intro_slot
            wrapped = list(seq)
            for i in range(entry.intro_slot, n):
                c = int(entry.slots[i])
                if c != wrapped[-1][0]:
                    wrapped.append((c, i))
                    if len(wrapped) >= len(seq) + 2:
                        break

            for i in range(len(seq)):
                if i + 1 < len(wrapped):
                    c0, s0 = wrapped[i]
                    c1, _ = wrapped[i + 1]
                    r0, q0 = split_chord_id(c0)
                    r1, q1 = split_chord_id(c1)
                    bigrams[((r1 - r0) % 12, q0, q1)].append((entry.idx, s0, r0))
                if i + 2 < len(wrapped):
                    c0, s0 = wrapped[i]
                    c1, _ = wrapped[i + 1]
                    c2, _ = wrapped[i + 2]
                    r0, q0 = split_chord_id(c0)
                    r1, q1 = split_chord_id(c1)
                    r2, q2 = split_chord_id(c2)
                    trigrams[((r1 - r0) % 12, (r2 - r1) % 12, q0, q1, q2)].append((entry.idx, s0, r0))

        idx_obj = cls(entries, groups, dict(trigrams), dict(bigrams))

        if cache_path is not None:
            cp = Path(cache_path)
            cp.parent.mkdir(parents=True, exist_ok=True)
            tmp = cp.with_suffix(cp.suffix + ".tmp")
            tmp.write_bytes(
                pickle.dumps(
                    {"version": INDEX_VERSION, "songs": entries, "groups": groups, "trigrams": idx_obj.trigrams, "bigrams": idx_obj.bigrams},
                    protocol=pickle.HIGHEST_PROTOCOL,
                )
            )
            tmp.replace(cp)

        return idx_obj


def transposed_slots(entry: SongEntry, shift: int) -> np.ndarray:
    """Return ``entry.slots`` transposed by ``shift`` semitones."""
    return TRANSPOSE_TABLE[shift % 12, entry.slots]
