"""Songs: the songbook, progressions, the user's own, and moving them between keys.

A song is a plain dict, the same on disk, in the app and in the band process::

    {"id", "title", "composer", "key": "F", "minor": False, "style", "genre", "bpm",
     "meter": 4, "bars": ["Gm7 C7", ...], "marks": {"0": "A", "8": "B"}, "source": {...}}
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..analysis import ireal
from ..analysis.changes import parse_chord_symbol
from ..analysis.ireal_form import main_time, play_order
from ..engine import band_chart
from ..engine.genres import DEFAULT, FOR_STYLE, GENRES, TEMPO_FOR_STYLE
from ..engine.harmony import plain_symbol
from . import playlists
from .progressions import PROGRESSIONS

ROOT = Path(__file__).resolve().parents[2]
VIGILANTE = ROOT / "logic-arranger/songs/the-vigilante/song.json"
HOME = ROOT / "data/bandbox"

LETTERS = "CDEFGAB"
NATURAL = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
MAJOR_KEYS = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
MINOR_KEYS = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B")
SIMPLE = ("C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
_NOTE = re.compile(r"^([A-G])([b#]?)(.*?)(?:/([A-G])([b#]?))?$")


class SongError(ValueError):
    pass


def pc(note: str) -> int:
    return (NATURAL[note[0]] + {"b": -1, "#": 1}.get(note[1:2], 0)) % 12


# ----- keys -------------------------------------------------------------------------

def _move(note: str, old: str, new: str) -> str:
    """The same degree of the scale in the new key, spelled as a musician would."""
    letter = LETTERS[(LETTERS.index(note[0]) - LETTERS.index(old[0]) + LETTERS.index(new[0])) % 7]
    want = (pc(note) - pc(old) + pc(new)) % 12
    bend = (want - NATURAL[letter] + 6) % 12 - 6
    if bend in (-1, 0, 1) and letter + {-1: "b", 0: "", 1: "#"}[bend] not in ("Cb", "Fb", "E#", "B#"):
        return letter + {-1: "b", 0: "", 1: "#"}[bend]
    return SIMPLE[want]


def transpose_symbol(symbol: str, old: str, new: str) -> str:
    m = _NOTE.match(symbol)
    if old == new or not m:
        return symbol
    root, accidental, quality, bass, bass_accidental = m.groups()
    out = _move(root + accidental, old, new) + quality
    return out + ("/" + _move(bass + (bass_accidental or ""), old, new) if bass else "")


def key_name(tonic_pc: int, minor: bool) -> str:
    return (MINOR_KEYS if minor else MAJOR_KEYS)[tonic_pc % 12]


def in_key(song: dict, shift: int) -> tuple[str, list[str]]:
    """(tonic, bars) of a song moved by ``shift`` semitones."""
    old = song["key"]
    new = old if shift % 12 == 0 else key_name(pc(old) + shift, song.get("minor", False))
    return new, [" ".join(transpose_symbol(c, old, new) for c in bar.split()) for bar in song["bars"]]


# ----- degrees, for progressions ------------------------------------------------------

_DEGREES = ("1", "b2", "2", "b3", "3", "4", "#4", "5", "b6", "6", "b7", "7")


def degrees(bars: list[str], key: str = "C") -> list[str]:
    """Bars as scale degrees: ``Dm7 G7`` in C is ``2m7 57``, shown as "2 5" with qualities."""
    out = []
    for bar in bars:
        got = []
        for c in bar.split():
            p = parse_chord_symbol(c)
            got.append(_DEGREES[(pc(p.root) - pc(key)) % 12] + ("-" if re.match(r"m(?!aj)|dim", p.quality) else ""))
        out.append(" ".join(got))
    return out


# ----- making songs ---------------------------------------------------------------------

def _slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-") or "song"


def _split_key(key: str) -> tuple[str, bool]:
    minor = key.endswith("-") or key.endswith("m")
    return key.rstrip("-m") or "C", minor


def _symbols(chords: list[str]) -> str:
    good = [c.display for c in (parse_chord_symbol(plain_symbol(x)) for x in chords) if c]
    return " ".join(good)


@lru_cache(maxsize=1)
def _catalog() -> dict[str, ireal.Standard]:
    found = ireal.load_catalog() or ireal.auto_import_if_available() or []
    out: dict[str, ireal.Standard] = {}
    for t in found:
        slug, n = _slug(t.title), 2
        key = slug
        while key in out:
            key, n = f"{slug}-{n}", n + 1
        out[key] = t
        _BOOKS[key] = [playlists.JAZZ]
    by_title: dict[str, list[str]] = {}
    for i, t in out.items():
        by_title.setdefault(_slug(t.title), []).append(i)
    for t in playlists.all_tunes():              # after the first songbook, so its ids never change
        slug, n = _slug(t.title), 2
        same = next((i for i in by_title.get(slug, ()) if _same_chart(out[i], t)), None)
        if same is None:
            same = slug
            while same in out:
                same, n = f"{slug}-{n}", n + 1
            out[same] = t
            by_title.setdefault(slug, []).append(same)
        if t.playlist not in _BOOKS.setdefault(same, []):
            _BOOKS[same].append(t.playlist)
    return out


_BOOKS: dict[str, list[str]] = {}                # id -> the playlists it is in


def _same_chart(a: ireal.Standard, b: ireal.Standard) -> bool:
    x, y = from_standard(a, ""), from_standard(b, "")
    return (x["key"], x["minor"], x["bars"]) == (y["key"], y["minor"], y["bars"])


def _composer(t: ireal.Standard) -> str:
    return t.composer if isinstance(t, playlists.PlaylistTune) else _first_name_first(t.composer)


def _first_name_first(name: str) -> str:
    """The songbook writes "Davis Miles" and "Jobim Antonio-Carlos"."""
    words = name.split()
    return name if len(words) < 2 or "," in name else " ".join([words[-1].replace("-", " "), *words[:-1]])


def from_standard(t: ireal.Standard, song_id: str) -> dict:
    """A tune from the songbook, its repeats and endings written out."""
    order, labels, intro = play_order(t.chord_string) if t.chord_string else (t.measures, {}, 0)
    bars, marks = [], {}
    for i, chords in enumerate(order):
        text = _symbols(chords) or (bars[-1].split()[-1] if bars else "")
        if i in labels:
            marks[str(len(bars))] = labels[i]
        if text:
            bars.append(text)
    key, minor = _split_key(t.key)
    genre = getattr(t, "genre", "") or FOR_STYLE.get(t.style, DEFAULT)
    top, bottom = (main_time(t.chord_string) if t.chord_string else None) or t.time_signature
    # Six-eight and nine-eight go in three; twelve-eight is four beats of triplets.
    meter = top if bottom == 4 and top in (2, 3, 4, 5, 6, 7) else 3 if top in (6, 9) else 4
    if GENRES[genre].meter and GENRES[genre].meter != meter:
        genre = DEFAULT                          # a waltz in name, but most of it is not
    return {"id": song_id, "title": t.title, "composer": _composer(t), "key": key, "minor": minor, "style": t.style,
            "genre": genre, "bpm": t.bpm if 40 <= (t.bpm or 0) <= 320 else TEMPO_FOR_STYLE.get(t.style, GENRES[genre].bpm),
            "meter": meter, "bars": bars, "marks": {"0": ""} | marks, "intro": intro, "source": {"kind": "songbook"}}


def from_progression(i: int) -> dict:
    name, group, genre, text, about = PROGRESSIONS[i]
    bars = [_symbols(b.split()) for b in text.split("|")]
    first = parse_chord_symbol(bars[0].split()[0])
    minor = bool(re.search(r"^minor (?!-)|\bminor$", name.lower()) and "major" not in name.lower() and "four" not in name.lower()
                 or first.root == "C" and re.match(r"m(?!aj)", first.quality))
    return {"id": f"p-{_slug(name)}", "title": name, "composer": about, "key": "C", "minor": minor, "style": group, "genre": genre,
            "bpm": GENRES[genre].bpm, "meter": GENRES[genre].meter or 4, "bars": bars, "marks": {"0": ""},
            "source": {"kind": "progression"}}


@lru_cache(maxsize=1)
def progressions() -> list[dict]:
    out = [from_progression(i) for i in range(len(PROGRESSIONS))]
    for s in out:
        s["degrees"] = degrees(s["bars"])
    return out


def vigilante() -> dict | None:
    """The user's own tune, with the feel its chart asks for in every bar."""
    if not VIGILANTE.exists():
        return None
    c = band_chart.from_song_json(VIGILANTE)
    return {"id": "the-vigilante", "title": "The Vigilante", "composer": "", "key": "A", "minor": False, "style": "Original",
            "genre": DEFAULT, "bpm": 140, "meter": 4, "bars": [" ".join(x.display for x in b) for b in c.bars],
            "marks": {str(i): h.section for i, h in enumerate(c.hints) if h.start},
            "hints": [{"bass": h.bass, "drums": h.drums, "lift": h.lift} for h in c.hints], "source": {"kind": "original"}}


def parse_text(text: str, meter: int = 4) -> tuple[list[str], dict[str, str]]:
    """Bars and section marks from typed chords. ``[A]`` starts a section."""
    bars: list[str] = []
    marks: dict[str, str] = {}
    for part in re.split(r"(\[[^\]]*\])", text.replace("\n", " | ")):
        if part.startswith("["):
            marks[str(len(bars))] = part[1:-1].strip()[:24]
            continue
        cells = [b.strip() for b in part.split("|")]
        cells = [b for b in cells if b]
        if cells:
            before = [bars[-1]] if bars else []      # so % works across a section mark
            try:
                read = band_chart._bars(" | ".join(before + cells), "chart")[len(before):]
            except band_chart.ChartError as exc:
                raise SongError(str(exc).removeprefix("chart: ")) from exc
            bars += [" ".join(c.display for c in b[:meter]) for b in read]
    if not bars:
        raise SongError("There are no chords in that.")
    if len(bars) > 1000:
        raise SongError("That is more than 1000 bars.")
    marks = {k: v for k, v in marks.items() if int(k) < len(bars)}
    marks.setdefault("0", "")
    return bars, marks


def to_text(song: dict) -> str:
    """A song as typed chords, four bars a line: the other way round from parse_text."""
    lines, line = [], []
    for i, bar in enumerate(song["bars"]):
        mark = song["marks"].get(str(i))
        if line and (len(line) == 4 or mark is not None):
            lines.append(" | ".join(line))
            line = []
        if mark:
            lines.append(f"[{mark}]")
        line.append(bar)
    return "\n".join(lines + ([" | ".join(line)] if line else []))


# What makes a key likely, fitted on half of the songbook and right for 85% of the
# other half: roots and thirds in the scale, tonic chords, fives, fives that
# resolve, resting on the tonic at the end and the start, being minor, home near the end.
_KEY_WEIGHTS = (4.04, 3.24, 9.07, 3.16, 9.19, 0.83, 2.28, -2.16, 1.44)
_MINOR, _DOMINANT = re.compile(r"m(?!aj)"), re.compile(r"7|9|13|alt")


def guess_key(bars: list[str]) -> tuple[str, bool]:
    """The key a chart is most likely in."""
    chords = []
    for bar in bars:
        symbols = bar.split()
        for c in map(parse_chord_symbol, symbols):
            if c:
                chords.append((pc(c.root), bool(_MINOR.match(c.quality)), bool(_DOMINANT.match(c.quality)), "b5" in c.quality, 1 / len(symbols)))
    if not chords:
        return "C", False
    total = sum(c[4] for c in chords)
    best = (-1e9, 0, False)
    for tonic in range(12):
        for minor in (False, True):
            scale = {(tonic + n) % 12 for n in ((0, 2, 3, 5, 7, 8, 10, 11) if minor else (0, 2, 4, 5, 7, 9, 11))}
            home = lambda c: c[0] == tonic and c[1] == minor
            f = [0.0] * 5
            for i, c in enumerate(chords):
                root, is_minor, dominant, flat5, w = c
                f[0] += w * (root in scale)
                f[1] += w * ((root + (3 if is_minor else 4)) % 12 in scale)
                f[2] += w * (home(c) and not dominant and not flat5)
                five = root == (tonic + 7) % 12 and dominant
                f[3] += w * five
                f[4] += w * (five and home(chords[(i + 1) % len(chords)]))
            f = [x / total for x in f] + [home(chords[-1]), home(chords[0]), minor, any(map(home, chords[-4:]))]
            score = sum(a * b for a, b in zip(_KEY_WEIGHTS, f))
            if score > best[0]:
                best = (score, tonic, minor)
    return key_name(best[1], best[2]), best[2]


# ----- the library ------------------------------------------------------------------------

class Library:
    """Everything that can be played, and the user's own songs on disk."""

    def __init__(self, home: Path = HOME) -> None:
        self.home = home
        self.songs = home / "songs"

    def index(self) -> list[list]:
        """The songbook as short rows: id, title, composer, key, style, meter, bars, playlists."""
        return [[i, t.title, _composer(t), t.key.replace("-", "m"), t.style, t.time_signature[0], len(t.measures), _BOOKS[i]] for i, t in _catalog().items()]

    def mine(self) -> list[dict]:
        out = []
        for f in sorted(self.songs.glob("*.json"), key=lambda f: -f.stat().st_mtime):
            try:
                out.append(json.loads(f.read_text()))
            except (OSError, ValueError):
                continue
        v = vigilante()
        return out + ([v] if v and not any(s["id"] == v["id"] for s in out) else [])

    def get(self, song_id: str) -> dict:
        path = self._path(song_id)
        if path.exists():
            return json.loads(path.read_text())
        if song_id == "the-vigilante" and (v := vigilante()):
            return v
        for s in progressions():
            if s["id"] == song_id:
                return s
        t = _catalog().get(song_id)
        if t is None:
            raise SongError("That song is not in the library.")
        return from_standard(t, song_id)

    def _path(self, song_id: str) -> Path:
        if not re.fullmatch(r"[a-z0-9-]{1,120}", song_id):
            raise SongError("That is not a song name.")
        return self.songs / f"{song_id}.json"

    def save(self, song: dict[str, Any]) -> dict:
        """Check a song and write it to disk. A new one gets an id of its own."""
        meter = int(song.get("meter") or 4)
        if not 2 <= meter <= 7:
            raise SongError("The meter has to be from 2 to 7 beats.")
        bars, marks = parse_text(" | ".join(str(b) for b in song.get("bars") or []), meter)
        given = song.get("marks") or marks
        key, minor = (str(song["key"]), bool(song.get("minor"))) if song.get("key") else guess_key(bars)
        if not re.fullmatch(r"[A-G][b#]?", key):
            raise SongError("That is not a key.")
        genre = song.get("genre") if song.get("genre") in GENRES else DEFAULT
        title = str(song.get("title") or "Untitled").strip()[:120] or "Untitled"
        clean = {"id": "", "title": title, "composer": str(song.get("composer") or "")[:120], "key": key, "minor": minor,
                 "style": str(song.get("style") or "My song")[:40], "genre": genre, "bpm": max(40, min(320, int(song.get("bpm") or GENRES[genre].bpm))),
                 "meter": meter, "bars": bars, "marks": {str(int(k)): str(v)[:24] for k, v in given.items() if 0 <= int(k) < len(bars)} or {"0": ""},
                 "source": song.get("source") or {"kind": "typed"}, "saved": int(time.time())}
        for extra in ("hints", "bar_times"):         # only true for the bars they were made for
            if isinstance(song.get(extra), list) and len(song[extra]) >= len(bars):
                clean[extra] = song[extra]
        if song.get("intro"):
            clean["intro"] = min(int(song["intro"]), len(bars) - 1)
        self.songs.mkdir(parents=True, exist_ok=True)
        song_id = str(song.get("id") or "")
        if not song_id or song_id.startswith("p-") or not self._path(song_id).exists():
            base = "my-" + _slug(title)[:80]
            song_id, n = base, 2
            while self._path(song_id).exists():
                song_id, n = f"{base}-{n}", n + 1
        clean["id"] = song_id
        path = self._path(song_id)
        new = path.with_suffix(".tmp")
        new.write_text(json.dumps(clean, indent=1))
        new.replace(path)
        return clean

    def remove(self, song_id: str) -> None:
        """Take a song out of the list. The file is kept in ``removed`` next to it."""
        path = self._path(song_id)
        if not path.exists():
            raise SongError("Only your own songs can be removed.")
        away = self.home / "removed"
        away.mkdir(parents=True, exist_ok=True)
        path.replace(away / f"{song_id}-{int(time.time())}.json")

    def match(self, title: str) -> dict | None:
        """The songbook tune a video or file name is about, if one clearly is."""
        words = lambda s: _slug(re.sub(r"[\(\[][^)\]]*[\)\]]", " ", s)).split("-")
        have = words(title)
        text = " " + " ".join(have) + " "
        best: tuple[float, str] | None = None
        for i, t in _catalog().items():
            want = words(t.title)
            name = " ".join(want)
            if f" {name} " not in text or len(name) < 4:
                continue
            composer = set(words(t.composer)) & set(have)
            score = len(name) + 6 * len(composer) - (6 if len(want) == 1 and not composer and len(have) > 6 else 0)
            if len(want) == 1 and not composer and len(have) > 3 and not text.startswith(f" {name} ") and not re.search(rf"[-|:] *{re.escape(t.title)}\b", title, re.I):
                continue                             # one common word somewhere in a sentence is not a title
            if best is None or score > best[0]:
                best = (score, i)
        return from_standard(_catalog()[best[1]], best[1]) if best else None
