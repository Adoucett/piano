"""iReal Pro's other playlists: every tune is there, reads right and can be played."""
from __future__ import annotations

from collections import Counter

import pytest

from backend.analysis import ireal
from backend.analysis.changes import parse_chord_symbol
from backend.bandbox import playlists, songs
from backend.bandbox.arrange import arrange
from backend.bandbox.band import BandProcess
from backend.engine.genres import GENRES
from backend.engine.harmony import not_understood
from backend.engine.style_reactive import Tweaks
from backend.tests.test_live_band import rehearse

LIB = songs.Library()
INDEX = LIB.index()
SIZES = {"Jazz 1460": 1460, "Brazilian 220": 220, "Latin 50": 50, "Blues 50": 54, "Pop 400": 403, "Country 50": 50, "Holiday 100": 100}


def test_every_tune_of_every_playlist_is_in_the_songbook():
    assert Counter(b for row in INDEX for b in row[7]) == SIZES
    assert len(INDEX) == len({row[0] for row in INDEX}) == 2309
    for f in playlists.FOLDER.glob("*.txt"):
        assert playlists.read(f.read_text())[1] == []


def test_the_first_songbook_kept_its_ids():
    first = [songs._slug(t.title) for t in ireal.load_catalog()]
    assert [songs._slug(row[1]) for row in INDEX[:1460]] == first and all("Jazz 1460" in row[7] for row in INDEX[:1460])


def test_a_quotation_mark_does_not_end_the_playlist():
    titles = {row[1] for row in INDEX}
    assert {"Tequila", "Time After Time (Cyndi Lauper)", "Love Dance"} <= titles


def test_the_same_chart_is_there_once_and_another_chart_twice():
    rows = {row[0]: row for row in INDEX}
    assert rows["wave"][7] == ["Jazz 1460", "Brazilian 220"] and "wave-2" not in rows
    assert rows["hello"][7] == ["Jazz 1460"] and rows["hello-2"][7] == ["Pop 400"]


def test_credits_read_the_right_way_round():
    assert [playlists._credit(x) for x in ("Dylan Bob", "Jobim Antonio-Carlos", "Temperton) Heatwave (Rod", "Bee Gees (Barry Gibb-Robin Gibb)", "Simon and Garfunkel")] == \
        ["Bob Dylan", "Antonio Carlos Jobim", "Heatwave (Rod Temperton)", "Bee Gees (Barry Gibb-Robin Gibb)", "Simon and Garfunkel"]


NEW = [row[0] for row in INDEX if "Jazz 1460" not in row[7]]


def test_every_new_chart_is_understood_and_has_a_style_that_exists():
    qualities = set()
    for i in NEW:
        s = LIB.get(i)
        assert s["bars"] and s["genre"] in GENRES and 40 <= s["bpm"] <= 320 and 2 <= s["meter"] <= 7, i
        for shift in (0, 5):
            for bar in songs.in_key(s, shift)[1]:
                chords = [parse_chord_symbol(c) for c in bar.split()]
                assert chords and all(chords), (i, bar)
                qualities |= {c.quality for c in chords}
    assert not_understood(qualities) == []


@pytest.mark.parametrize("part", range(8))
def test_the_band_can_play_every_new_tune(part, caplog):
    for i in NEW[part::8]:
        s = LIB.get(i)
        chart = BandProcess()._chart(arrange(s, genre=s["genre"]))
        n = min(8, chart.length)
        result = rehearse([], n, chart, chart.hints, bpb=chart.beats_per_bar, bpm=s["bpm"], genre=GENRES[s["genre"]], tweaks=Tweaks(drive=True))
        kinds = Counter(e.channel_kind for _, evs in result for e in evs)
        assert kinds["bass"] and kinds["drums"], (i, kinds)
    assert not caplog.records, caplog.text[:2000]     # a musician's mistake is only logged


def test_a_chart_marked_only_jazz_does_not_come_up_as_rock():
    assert {LIB.get(i)["genre"] for i in ("baby-it-s-cold-outside", "deck-the-halls-jazz", "santa-baby", "snowfall")} <= {"medium-swing", "slow-swing", "ballad"}


def test_a_pasted_playlist_or_song_is_read_whole(monkeypatch, tmp_path):
    link = (playlists.FOLDER / "country-50.txt").read_text()
    tunes, failed = playlists.read(link)
    assert len(tunes) == 50 and not failed
    one = link.split("===")[0]
    assert [t.title for t in playlists.read(one)[0]] == [tunes[0].title]
    good, bad = playlists.read(one + "===Broken=X==Pop=C==nothing==0=0===My list")
    assert len(good) == 1 and bad == ["Broken"]           # said, not dropped in silence
