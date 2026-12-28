"""Chord charts for the live band, from a song.json, plain text, or the iReal catalog."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..analysis import ireal
from ..analysis.changes import ParsedChord, parse_chord_symbol
from ..analysis.ireal_form import play_order
from ..analysis.sections import parse_irealpro_sections
from ..analysis.song_form import SongForm
from .harmony import plain_symbol
from .style_reactive import BASS_FEELS, DRUM_FEELS, BarHint


class ChartError(ValueError):
    pass


@dataclass
class Chart:
    name: str
    bars: list[list[ParsedChord]]
    hints: list[BarHint] = field(default_factory=list)   # one per bar of the form
    song_form: SongForm | None = None
    beats_per_bar: int = 4
    first_tick: int = 0          # where bar 1 of the chart sits in a recorded take

    @property
    def length(self) -> int:
        return len(self.hints) or len(self.bars)


def _bars(text: str, where: str) -> list[list[ParsedChord]]:
    """Also reads ``%`` (same as the bar before), ``N.C.`` (keep the last chord)
    and shorthand spellings such as ``C-7`` and ``C^7``."""
    out: list[list[ParsedChord]] = []
    for bar in text.strip().strip("|").split("|"):
        chords = []
        for token in bar.replace(",", " ").split():
            if token in ("%", "x") or token.replace(".", "").upper() == "NC":
                if not out and not chords:
                    raise ChartError(f'{where}: "{token}" needs a chord before it')
                chords += [] if chords else out[-1] if token in ("%", "x") else out[-1][-1:]
                continue
            c = parse_chord_symbol(plain_symbol(token))
            if c is None:
                raise ChartError(f'{where}: cannot read the chord "{token}"')
            chords.append(c)
        if not chords:
            raise ChartError(f"{where}: there is an empty bar")
        out.append(chords)
    return out


def from_text(text: str, name: str = "chart") -> Chart:
    """``"A7 | D7 G7 | ..."``: bars split by ``|``, chords by spaces."""
    bars = _bars(text, name)
    # Eight-bar phrases, unless that does not fit: a blues is one section of twelve.
    size = 8 if len(bars) % 8 == 0 else len(bars)
    return Chart(name, bars, [BarHint(start=i % size == 0) for i in range(len(bars))])


def from_song_json(path: str | Path) -> Chart:
    """The song format of ``logic-arranger``. Bass and drum feels it sets are
    followed; where it sets none, the band chooses by how the player plays."""
    path = Path(path)
    song = json.loads(path.read_text())
    bars: list[list[ParsedChord]] = []
    hints: list[BarHint] = []
    for sec in song["sections"]:
        name = sec.get("name", "")
        bass, drums = sec.get("bass", "auto"), sec.get("drums", "auto")
        if bass not in BASS_FEELS or drums not in DRUM_FEELS:
            raise ChartError(f"{name}: unknown bass or drums feel ({bass}, {drums})")
        new = _bars(sec["chords"], name) * int(sec.get("repeat", 1))
        bars += new
        hints += [BarHint(name, i == 0, bass, drums, float(sec.get("lift", 0))) for i in range(len(new))]
    return Chart(path.parent.name if path.stem == "song" else path.stem, bars, hints,
                 first_tick=(int(song.get("first_bar", 1)) - 1) * 4 * 960)


def from_tune(title: str) -> Chart:
    """A standard from the app's iReal catalog, with its repeats and endings."""
    catalog = ireal.load_catalog() or ireal.auto_import_if_available() or []
    want = title.strip().lower()
    found = [s for s in catalog if s.title.lower() == want] or [s for s in catalog if want in s.title.lower()]
    if not found:
        raise ChartError(f'no tune called "{title}" in the iReal catalog')
    if len({s.title for s in found}) > 1:
        raise ChartError(f'"{title}" matches several tunes: ' + ", ".join(sorted({s.title for s in found})[:8]))
    tune = found[0]
    if tune.chord_string:
        order, marks, _ = play_order(tune.chord_string)
        bars, hints, section = [], [], ""
        for i, chords in enumerate(order):
            read = [c for c in map(parse_chord_symbol, map(plain_symbol, chords)) if c]
            section = marks.get(i, section)
            bars.append(read or bars[-1][-1:] if bars else read)
            hints.append(BarHint(section, i == 0 or i in marks))
        if bars and all(bars):
            return Chart(tune.title, bars, hints, None, tune.time_signature[0])
    measures, sections = tune.measures, []
    if tune.chord_string:
        measures, _ = ireal.parse_chord_string(tune.chord_string)
        sections = parse_irealpro_sections(tune.chord_string)
    form = SongForm(measures, sections)
    if sum(1 for _ in form.iter_form()) < len([m for m in measures if m]):
        form = SongForm(measures, [])                # its repeat signs were misread: play it as written
    hints, section = [], ""
    for i, fb in enumerate(form.iter_form()):        # only a section's first bar is labelled
        section = fb.section_label or section
        hints.append(BarHint(section, i == 0 or bool(fb.section_label)))
    bars = [[c for c in map(parse_chord_symbol, m) if c] for m in measures]
    return Chart(tune.title, [b for b in bars if b], hints, form, tune.time_signature[0])
