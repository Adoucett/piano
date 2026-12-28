"""iReal Pro's other main playlists: Brazilian, Latin, Blues, Pop and Country,
and the Holiday 100 from https://forums.irealpro.com/threads/holiday.5105/.

Each file in ``data/ireal`` is one ``irealb://`` link as published on
https://www.irealpro.com/main-playlists/, chord charts only. ``pyRealParser`` stops
at the first quotation mark in a playlist, which loses every tune after it, so the
link is taken apart here, a tune at a time.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from ..analysis.ireal import Standard
from ..analysis.ireal_form import main_time, play_order
from ..engine.genres import FOR_STYLE

log = logging.getLogger(__name__)
FOLDER = Path(__file__).resolve().parents[2] / "data/ireal"
JAZZ = "Jazz 1460"               # the songbook that was here first
_PREFIX = "1r34LbKcu7"
_AS_WRITTEN = {"Fher Olvera", "Gianluca Grigniani"}      # the rest of two words are "Dylan Bob"


@dataclass
class PlaylistTune(Standard):
    playlist: str = ""
    genre: str = ""


def _unscramble(text: str) -> str:
    """Every full fifty characters have been folded: ends and middle change places."""
    out = ""
    while len(text) > 50:
        part, text = text[:50], text[50:]
        if len(text) < 2:
            out += part
            continue
        s = list(part)
        for i in (*range(5), *range(10, 24)):
            s[i], s[49 - i] = s[49 - i], s[i]
        out += "".join(s)
    return (out + text).replace("XyQ", "   ").replace("LZ", " |").replace("Kcl", "| x")


def _credit(name: str) -> str:
    """"Dylan Bob" and "Temperton) Heatwave (Rod" the way they are said."""
    name = " ".join(name.split())
    if m := re.fullmatch(r"([^()]*\)) (.*\([^()]*)", name):
        return f"{m[2]} {m[1]}"
    words = name.split()
    if len(words) != 2 or name in _AS_WRITTEN or re.search(r"[(),]", name):
        return name
    return f"{words[1].replace('-', ' ')} {words[0]}"


def genre_for(style: str, backing: str, bpm: int, three: bool) -> str:
    """The nearest of our styles, from the chart's own style, the backing iReal Pro
    plays it with, and how fast it goes."""
    if three:
        return "jazz-waltz"
    if style in FOR_STYLE and (not backing or backing.startswith("Jazz")):
        return FOR_STYLE[style]
    both, has = f"{style} {backing}".lower(), lambda *words: any(w in both for w in words)
    if style in ("Jazz", "Polka 2-Feel") and not has("latin", "even"):       # "Jazz" says nothing more; the backing does
        if has("ballad", "slow"):
            return "ballad" if 0 < bpm <= 80 and "ballad" in both else "slow-swing"
        return "medium-swing"
    slow = 0 < bpm < 88 or (not bpm and has("ballad", "slow"))
    if has("reggae"):
        return "reggae"
    if has("disco"):
        return "disco"
    if has("country", "bluegrass"):
        return "pop-ballad" if slow or "ballad" in both else "country"
    if has("gypsy"):
        return "gypsy"
    if has("cha cha"):
        return "afro-cuban"
    if has("bolero", "tango", "bossa", "mpb"):       # no bolero or tango of our own: the nearest
        return "bossa"
    if re.search(r"\bson\b", both) or has("salsa", "mambo", "merengue"):
        return "salsa"
    if "funk" in style.lower():
        return "funk"
    if has("samba", "choro", "marchinha", "baião", "forro", "xote", "afoxe", "chacarera"):
        return "samba"
    if has("blues", "shuffle"):
        return "slow-blues" if slow or "slow" in both else "shuffle"
    if "12/8" in both and bpm <= 100:
        return "gospel"
    if has("soul", "rnb", "r'n'b"):
        return "neo-soul" if slow or "ballad" in both else "motown"
    if slow or ("ballad" in both and bpm < 100):
        return "pop-ballad"
    if has("latin"):
        return "afro-cuban"
    return "rock"


def _tune(text: str, playlist: str) -> PlaylistTune:
    title, last_first, _, style, key, _, music, backing, bpm, _ = (x.strip() for x in text.split("="))
    if _PREFIX not in music:
        raise ValueError("no chords")
    chart = _unscramble(music.split(_PREFIX, 1)[1])
    bars, _, _ = play_order(chart)
    if not bars:
        raise ValueError("no chords")
    meter = main_time(chart) or (4, 4)
    speed = int(bpm) if bpm.isdigit() else 0
    return PlaylistTune(title=title, composer=_credit(last_first), key=key, style=style, time_signature=meter, measures=bars,
                        chord_count=len(bars), bpm=speed, chord_string=chart, playlist=playlist,
                        genre=genre_for(style, backing, speed, meter in ((3, 4), (6, 8), (9, 8))))


def read(link: str) -> tuple[list[PlaylistTune], list[str]]:
    """(tunes, titles that could not be read) in an ``irealb://`` playlist link."""
    *tunes, name = unquote(link.strip()).removeprefix("irealb://").split("===")
    if _PREFIX in name:                          # a single song has no playlist name after it
        tunes, name = [*tunes, name], ""
    out, failed = [], []
    for text in tunes:
        try:
            out.append(_tune(text, name.strip()))
        except (ValueError, IndexError) as exc:
            failed.append(text.split("=")[0].strip())
            log.warning("%s: cannot read %s: %s", name, failed[-1], exc)
    return out, failed


def all_tunes(folder: Path = FOLDER) -> list[PlaylistTune]:
    return [t for f in sorted(folder.glob("*.txt")) for t in read(f.read_text(encoding="utf-8"))[0]]


__all__ = ["FOLDER", "JAZZ", "PlaylistTune", "all_tunes", "genre_for", "read"]
