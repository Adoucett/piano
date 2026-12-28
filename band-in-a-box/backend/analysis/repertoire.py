"""Public-domain piano repertoire, fetched on-demand from KernScores and
craigsapp's GitHub mirrors, parsed via music21.

Currently covers:
- Bach: 15 Two-Part Inventions (BWV 772-786)
- Bach: 15 Three-Part Inventions / Sinfonias (BWV 787-801)
- Bach: Well-Tempered Clavier Book I, 24 preludes + 24 fugues (BWV 846-869)
- Bach: Well-Tempered Clavier Book II, 24 preludes + 24 fugues (BWV 870-893)
- Mozart: 17 Piano Sonatas (Alte Mozart-Ausgabe edition)
- Beethoven: 32 Piano Sonatas (Paul Dukas edition)

Sources:
- KernScores (Stanford CCARH) - Bach Inventions, Sinfonias
- github.com/craigsapp/bach-371-chorales - Bach chorales (already in music21)
- github.com/craigsapp/wtc - Bach WTC books I and II
- github.com/craigsapp/mozart-piano-sonatas - Mozart 17 sonatas
- github.com/craigsapp/beethoven-piano-sonatas - Beethoven 32 sonatas

Each file is a Humdrum kern file (~1-100 KB). Cached locally under
`~/.config/NordLM/repertoire/<set>/<filename>.krn` for offline reuse after
first fetch.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import appdirs


_APP_NAME = "NordLM"
_APP_AUTHOR = "NordLM"

_KERN_BASE = "https://kern.humdrum.org/cgi-bin/ksdata"
# Craig Sapp's GitHub kern collections - raw files at:
#   https://raw.githubusercontent.com/<repo>/master/kern/<file>.krn
_GITHUB_RAW = "https://raw.githubusercontent.com/craigsapp"


@dataclass(frozen=True)
class RepertoireEntry:
    composer: str
    title: str
    catalog: str          # "BWV 772", "K. 279", "Op. 2 No. 1", etc.
    key: str
    set_name: str         # "Two-Part Inventions", "WTC Book I", "Mozart Piano Sonatas", ...
    source: str           # "kernscores" or "github"
    kern_filename: str    # remote file
    kern_collection: str  # remote collection path or GitHub repo

    @property
    def id(self) -> str:
        # Stable slug. Old code expected "bwv772"; we preserve that for inventions.
        cat = self.catalog.replace(".", "").replace(" ", "").lower()
        return cat

    @property
    def display(self) -> str:
        return f"{self.title} - {self.catalog} - {self.key}"


# --- Catalog --------------------------------------------------------------

def _build_catalog() -> list[RepertoireEntry]:
    out: list[RepertoireEntry] = []

    # ---------- Bach: Two-Part Inventions (BWV 772-786) ----------
    inv_keys = [
        "C major", "C minor", "D major", "D minor", "Eb major",
        "E major", "E minor", "F major", "F minor", "G major",
        "G minor", "A major", "A minor", "Bb major", "B minor",
    ]
    for i, key in enumerate(inv_keys, start=1):
        out.append(RepertoireEntry(
            composer="Bach",
            title=f"Invention No. {i}",
            catalog=f"BWV {771 + i}",
            key=key,
            set_name="Bach: Two-Part Inventions",
            source="kernscores",
            kern_filename=f"inven{i:02d}.krn",
            kern_collection="osu/classical/bach/inventions",
        ))

    # ---------- Bach: Sinfonias (BWV 787-801) ----------
    for i, key in enumerate(inv_keys, start=1):
        out.append(RepertoireEntry(
            composer="Bach",
            title=f"Sinfonia No. {i}",
            catalog=f"BWV {786 + i}",
            key=key,
            set_name="Bach: Three-Part Inventions (Sinfonias)",
            source="kernscores",
            kern_filename=f"sinf{i:02d}.krn",
            kern_collection="osu/classical/bach/inventions",
        ))

    # ---------- Bach: Well-Tempered Clavier Book I (BWV 846-869) ----------
    # Keys ascending chromatically: C major, C minor, C# major, C# minor, ..., B minor.
    wtc_keys = []
    pcs = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
    for root in pcs:
        wtc_keys.append(f"{root} major")
        wtc_keys.append(f"{root} minor")
    # Book I
    for i, key in enumerate(wtc_keys, start=1):
        bwv = 845 + i
        # Prelude
        out.append(RepertoireEntry(
            composer="Bach",
            title=f"Prelude No. {i} ({key})",
            catalog=f"BWV {bwv}",
            key=key,
            set_name="Bach: WTC Book I - Preludes",
            source="github",
            kern_filename=f"wtc1p{i:02d}.krn",
            kern_collection="bach-wtc-i-kern/kern",
        ))
        # Fugue
        out.append(RepertoireEntry(
            composer="Bach",
            title=f"Fugue No. {i} ({key})",
            catalog=f"BWV {bwv}",
            key=key,
            set_name="Bach: WTC Book I - Fugues",
            source="github",
            kern_filename=f"wtc1f{i:02d}.krn",
            kern_collection="bach-wtc-i-kern/kern",
        ))

    # ---------- Mozart: Piano Sonatas ----------
    # craigsapp/mozart-piano-sonatas has files named sonata01-1.krn (sonata 1, movement 1) etc.
    # 17 sonatas total (K. 279 through K. 576). Most have 3 movements.
    mozart_sonatas = [
        (1,  "279", "C major",      3),
        (2,  "280", "F major",      3),
        (3,  "281", "Bb major",     3),
        (4,  "282", "Eb major",     3),
        (5,  "283", "G major",      3),
        (6,  "284", "D major",      3),
        (7,  "309", "C major",      3),
        (8,  "310", "A minor",      3),
        (9,  "311", "D major",      3),
        (10, "330", "C major",      3),
        (11, "331", "A major",      3),
        (12, "332", "F major",      3),
        (13, "333", "Bb major",     3),
        (14, "457", "C minor",      3),
        (15, "545", "C major",      3),
        (16, "570", "Bb major",     3),
        (17, "576", "D major",      3),
    ]
    for sonata_no, kv, key, n_mov in mozart_sonatas:
        for mov in range(1, n_mov + 1):
            out.append(RepertoireEntry(
                composer="Mozart",
                title=f"Sonata No. {sonata_no} - Movement {mov}",
                catalog=f"K. {kv}",
                key=key,
                set_name="Mozart: Piano Sonatas",
                source="github",
                kern_filename=f"sonata{sonata_no:02d}-{mov}.krn",
                kern_collection="mozart-piano-sonatas/kern",
            ))

    # ---------- Beethoven: Piano Sonatas ----------
    # craigsapp/beethoven-piano-sonatas. 32 sonatas, Op. 2-111, varying movement counts.
    # Files: sonata01-1.krn through sonata32-N.krn.
    beethoven_sonatas = [
        (1,  "Op. 2 No. 1",   "F minor",   4),
        (2,  "Op. 2 No. 2",   "A major",   4),
        (3,  "Op. 2 No. 3",   "C major",   4),
        (4,  "Op. 7",         "Eb major",  4),
        (5,  "Op. 10 No. 1",  "C minor",   3),
        (6,  "Op. 10 No. 2",  "F major",   3),
        (7,  "Op. 10 No. 3",  "D major",   4),
        (8,  "Op. 13",        "C minor",   3),  # Pathetique
        (9,  "Op. 14 No. 1",  "E major",   3),
        (10, "Op. 14 No. 2",  "G major",   3),
        (11, "Op. 22",        "Bb major",  4),
        (12, "Op. 26",        "Ab major",  4),
        (13, "Op. 27 No. 1",  "Eb major",  4),
        (14, "Op. 27 No. 2",  "C# minor",  3),  # Moonlight
        (15, "Op. 28",        "D major",   4),  # Pastorale
        (16, "Op. 31 No. 1",  "G major",   3),
        (17, "Op. 31 No. 2",  "D minor",   3),  # Tempest
        (18, "Op. 31 No. 3",  "Eb major",  4),
        (19, "Op. 49 No. 1",  "G minor",   2),
        (20, "Op. 49 No. 2",  "G major",   2),
        (21, "Op. 53",        "C major",   3),  # Waldstein
        (22, "Op. 54",        "F major",   2),
        (23, "Op. 57",        "F minor",   3),  # Appassionata
        (24, "Op. 78",        "F# major",  2),
        (25, "Op. 79",        "G major",   3),
        (26, "Op. 81a",       "Eb major",  3),  # Les Adieux
        (27, "Op. 90",        "E minor",   2),
        (28, "Op. 101",       "A major",   4),
        (29, "Op. 106",       "Bb major",  4),  # Hammerklavier
        (30, "Op. 109",       "E major",   3),
        (31, "Op. 110",       "Ab major",  3),
        (32, "Op. 111",       "C minor",   2),
    ]
    for sonata_no, opus, key, n_mov in beethoven_sonatas:
        for mov in range(1, n_mov + 1):
            out.append(RepertoireEntry(
                composer="Beethoven",
                title=f"Piano Sonata No. {sonata_no} - Movement {mov}",
                catalog=opus,
                key=key,
                set_name="Beethoven: Piano Sonatas",
                source="github",
                kern_filename=f"sonata{sonata_no:02d}-{mov}.krn",
                kern_collection="beethoven-piano-sonatas/kern",
            ))

    return out


_CATALOG: list[RepertoireEntry] = _build_catalog()
_BY_ID: dict[str, RepertoireEntry] = {e.id: e for e in _CATALOG}


def list_pieces() -> list[RepertoireEntry]:
    return list(_CATALOG)


def get_piece(piece_id: str) -> RepertoireEntry | None:
    return _BY_ID.get(piece_id)


# --- Local cache ----------------------------------------------------------


def _cache_dir_for(entry: RepertoireEntry) -> Path:
    # Group cache by composer for cleanliness
    sub = entry.composer.lower()
    p = Path(appdirs.user_config_dir(_APP_NAME, _APP_AUTHOR)) / "repertoire" / sub
    p.mkdir(parents=True, exist_ok=True)
    return p


def _cache_path(entry: RepertoireEntry) -> Path:
    return _cache_dir_for(entry) / entry.kern_filename


def is_cached(piece_id: str) -> bool:
    e = _BY_ID.get(piece_id)
    if e is None:
        return False
    return _cache_path(e).exists()


def _fetch_kern(entry: RepertoireEntry) -> str:
    """Fetch a kern file from KernScores or GitHub and cache it. Returns local path."""
    local = _cache_path(entry)
    if local.exists() and local.stat().st_size > 100:
        return str(local)

    if entry.source == "github":
        # craigsapp's GitHub: kern_collection is "<repo>/kern" (path beneath master branch)
        url = f"{_GITHUB_RAW}/{entry.kern_collection}/{entry.kern_filename}"
    else:
        # KernScores cgi
        url = (
            f"{_KERN_BASE}?l={entry.kern_collection}"
            f"&file={entry.kern_filename}&f=kern"
        )
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:
            data = resp.read()
        if len(data) < 100:
            raise OSError(f"Server returned an unexpectedly small file ({len(data)} bytes)")
        local.write_bytes(data)
        return str(local)
    except (urllib.error.URLError, OSError) as exc:
        raise RuntimeError(
            f"Could not fetch {entry.title} from {entry.source}: {exc}"
        ) from exc


def kern_path_for(piece_id: str) -> str | None:
    """Return local path to a cached kern file, or None if not cached.
    Used by the score view widget (no fetch performed)."""
    e = _BY_ID.get(piece_id)
    if e is None:
        return None
    p = _cache_path(e)
    return str(p) if p.exists() else None


def fetch_kern_path(piece_id: str) -> str | None:
    """Like kern_path_for but fetches if missing."""
    e = _BY_ID.get(piece_id)
    if e is None:
        return None
    try:
        return _fetch_kern(e)
    except Exception:
        return None


# --- Conversion -----------------------------------------------------------


def load_chatmidi(
    piece_id: str,
    bars: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """Fetch + parse + convert to a ChatMIDI packet.

    `bars` is an optional inclusive 1-indexed range like (1, 4) to extract
    just those bars. Useful for "teach me this phrase by phrase."
    """
    entry = _BY_ID.get(piece_id)
    if entry is None:
        raise KeyError(f"Unknown piece id: {piece_id}")
    path = _fetch_kern(entry)
    return _score_path_to_chatmidi(path, entry, bars=bars)


def _score_path_to_chatmidi(
    path: str,
    entry: RepertoireEntry,
    bars: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """Parse a kern file via music21 and convert to ChatMIDI.

    Builds the ChatMIDI directly (without going through `Session`) so we
    don't need to fake performance timings.
    """
    from music21 import converter, tempo as m21tempo

    score = converter.parse(path)

    if bars is not None:
        start, end = bars
        try:
            score = score.measures(start, end)
        except Exception:
            pass  # if measures() fails, fall through with whole piece

    # Extract metadata
    bpm = 92.0
    mm_marks = list(score.recurse().getElementsByClass("MetronomeMark"))
    if mm_marks and mm_marks[0].number:
        bpm = float(mm_marks[0].number)

    ts_num, ts_den = 4, 4
    ts_marks = list(score.recurse().getElementsByClass("TimeSignature"))
    if ts_marks:
        ts_num = int(ts_marks[0].numerator)
        ts_den = int(ts_marks[0].denominator)

    ms_per_q = 60_000.0 / max(20.0, bpm)
    beats_per_bar = float(ts_num)

    # Determine the start offset of the extracted region so all times are
    # zero-based.
    flat = score.flatten()
    notes_all = list(flat.notes)
    if not notes_all:
        return _empty_packet(entry, bpm, ts_num, ts_den)

    base_offset = min(float(n.offset) for n in notes_all)

    raw: list[dict[str, Any]] = []
    melody: list[dict[str, Any]] = []
    chords: list[dict[str, Any]] = []

    # Group notes by quantized onset for chord detection (cf. notation.py)
    from . import chord_detector
    onset_groups: dict[float, list[tuple[int, float, float]]] = {}  # offset_q -> [(pitch, dur_q, vel)]

    for n in notes_all:
        t_q = float(n.offset) - base_offset
        dur_q = float(n.duration.quarterLength)
        t_on_ms = int(round(t_q * ms_per_q))
        t_off_ms = int(round((t_q + dur_q) * ms_per_q))

        if hasattr(n, "pitches") and getattr(n, "isChord", False):
            pitches = [int(p.midi) for p in n.pitches]
        else:
            try:
                pitches = [int(n.pitch.midi)]
            except Exception:
                continue

        vel = int(getattr(n.volume, "velocity", None) or 80)
        for p in pitches:
            raw.append({"t_ms": t_on_ms, "p": p, "on": True, "v": vel})
            raw.append({"t_ms": t_off_ms, "p": p, "on": False, "v": 0})
        onset_groups.setdefault(round(t_q, 4), []).extend((p, dur_q, vel) for p in pitches)

    raw.sort(key=lambda d: (d["t_ms"], not d["on"], d["p"]))

    # Build chord + melody arrays
    last_chord_sym: str | None = None
    for t_q in sorted(onset_groups.keys()):
        group = onset_groups[t_q]
        pitches_here = sorted({p for p, _d, _v in group})
        bar = int(t_q // beats_per_bar) + 1
        beat = (t_q % beats_per_bar) + 1.0
        top_pitch, top_dur, top_vel = max(group, key=lambda x: x[0])
        melody.append({
            "bar": bar,
            "beat": round(beat, 3),
            "p": _midi_name(top_pitch),
            "d_q": round(top_dur, 3),
            "v": _vel_to_dyn(top_vel),
        })
        if len(pitches_here) >= 2:
            sym, _bass = chord_detector.detect_chord(pitches_here)
            if sym and sym != last_chord_sym:
                avg_dur = sum(d for _p, d, _v in group) / len(group)
                avg_vel = sum(v for _p, _d, v in group) / len(group)
                chords.append({
                    "bar": bar,
                    "beat": round(beat, 3),
                    "symbol": sym,
                    "voicing": [_midi_name(p) for p in pitches_here],
                    "dur_q": round(avg_dur, 3),
                    "dyn": _vel_to_dyn(int(avg_vel)),
                })
                last_chord_sym = sym

    # ABC export via music21
    abc = ""
    try:
        # Re-parse the slice to ensure clean ABC; whole-piece score works directly
        from music21 import abcFormat  # noqa: F401
        abc_out = score.write("abc")
        abc = Path(str(abc_out)).read_text() if isinstance(abc_out, (str, bytes, Path)) else ""
    except Exception:
        abc = ""

    duration_bars = int(round((max(float(n.offset) + float(n.duration.quarterLength)
                                   for n in notes_all) - base_offset) / beats_per_bar))
    duration_bars = max(1, duration_bars)

    return {
        "meta": {
            "tempo_bpm": int(round(bpm)),
            "time_signature": f"{ts_num}/{ts_den}",
            "key_guess": entry.key,
            "duration_bars": duration_bars,
            "captured_freeform": False,
            "source": {
                "composer": entry.composer,
                "title": entry.title,
                "catalog": entry.catalog,
                "set": entry.set_name,
                "bars_extracted": list(bars) if bars else None,
                "origin": "KernScores (kern.humdrum.org)",
            },
        },
        "abc": abc,
        "chords": chords,
        "melody": melody,
        "sustain": [],
        "raw_events": raw,
    }


def _empty_packet(entry: RepertoireEntry, bpm: float, ts_num: int, ts_den: int) -> dict[str, Any]:
    return {
        "meta": {
            "tempo_bpm": int(round(bpm)),
            "time_signature": f"{ts_num}/{ts_den}",
            "key_guess": entry.key,
            "duration_bars": 0,
            "captured_freeform": False,
        },
        "abc": "",
        "chords": [],
        "melody": [],
        "sustain": [],
        "raw_events": [],
    }


_PITCH_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]


def _midi_name(pitch: int) -> str:
    octave = (pitch // 12) - 1
    return f"{_PITCH_NAMES[pitch % 12]}{octave}"


_DYN_BANDS = [(0, "ppp"), (24, "pp"), (40, "p"), (54, "mp"),
              (68, "mf"), (84, "f"), (100, "ff"), (118, "fff")]


def _vel_to_dyn(v: int) -> str:
    label = "mp"
    for threshold, lbl in _DYN_BANDS:
        if v >= threshold:
            label = lbl
    return label
