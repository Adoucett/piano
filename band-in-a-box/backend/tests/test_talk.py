"""Talk to the Band: what the model proposes is checked, timed and can be taken back. No network."""
from __future__ import annotations

import asyncio
import json

import pytest

from backend.bandbox.leader import NORMAL, Leader, Phrases
from backend.bandbox.studio import Studio
from backend.bandbox.talk import find
from backend.director.gemini import clean_idea


@pytest.fixture
def studio(tmp_path):
    s = Studio(tmp_path, silent=True)
    s.sent = []
    s._send = lambda op, **d: s.sent.append((op, json.loads(json.dumps(d))))
    return s


def test_it_finds_the_tune_he_means(studio):
    rows = studio.library.index()
    assert find(rows, "ok now I want blackbird by brad Mehldau trio")[0][1] == "Blackbird"
    assert "All The Things You Are" in [r[1].title() for r in find(rows, "lets play all the thigns you are")[:2]]
    assert find(rows, "make it quieter please") == [] or len(find(rows, "make it quieter please")) <= 12


def test_one_request_sets_up_everything_and_undo_takes_it_back(studio):
    found = find(studio.library.index(), "blackbird")
    before = studio.talk.setup()
    studio.talk.take({"say": "Blackbird it is.", "song_id": found[0][0], "style": "even-eighths", "tempo": 96, "trio": "mehldau",
                      "settings": {"interplay": True, "busy": 9, "bass": "slap", "free": True}, "director": {"initiative": 500}}, found)
    assert studio.song["title"] == "Blackbird" and studio.genre == "even-eighths" and studio.bpm == 96
    assert studio.players["bass"] == "storyteller" and studio.tweaks["busy"] == 0.5 and studio.tweaks["bass"] == "auto" and not studio.tweaks["free"]
    assert studio.leader.director["initiative"] == 100 and studio.playing == "stopped"
    studio.talk.take_back()
    after = studio.talk.setup()
    assert {k: v for k, v in after.items() if k != "players"} == {k: v for k, v in before.items() if k != "players"} and set(after["players"].values()) == {"neutral"}


def test_a_tune_he_does_not_have_is_not_made_up(studio):
    was = studio.song["id"]
    studio.talk.take({"say": "Here.", "song_id": "a-tune-from-nowhere"}, [])
    assert studio.song["id"] == was and "not in the songbook" in studio.talk.said[-1]["text"]


def test_while_playing_it_waits_for_the_next_four(studio):
    studio.playing = "playing"
    studio.talk.take({"say": "Brushes.", "settings": {"drums": "brushes"}}, [])
    for n in (0, 1, 2):
        studio.talk.bar(n)
    assert studio.tweaks["drums"] == "auto"
    studio.talk.bar(3)
    assert studio.tweaks["drums"] == "brushes"


def test_a_new_vamp_in_seven_and_nonsense_chords(studio):
    studio.talk.take({"say": "", "style": "bossa", "tempo": 240, "original": {"title": "Seven", "key": "D", "meter": 7, "bars": ["Dm9", "G13"]}}, [])
    assert studio.song["title"] == "Seven" and studio.plans[studio.revision]["meter"] == 7 and studio.bpm == 240
    studio.talk.take({"say": "", "original": {"title": "Bad", "bars": ["hello there"]}}, [])
    assert studio.song["title"] == "Seven" and studio.talk.said[-1].get("trouble")


def test_setups_are_kept_and_found_again(studio, tmp_path):
    studio.do_tempo({"bpm": 77})
    studio.do_play({})
    studio.playing = "stopped"
    studio.talk.take({"say": "Kept.", "save_as": "late", "remember": "Likes it dark."}, [])
    studio.do_tempo({"bpm": 200})
    again = Studio(tmp_path, silent=True)
    again._send = lambda *a, **k: None
    assert again.talk.kept["tastes"] == ["Likes it dark."] and again.talk._setups()[-1]["tempo"] == 77
    again.talk.take({"say": "", "recall": "saved:late"}, [])
    assert again.bpm == 77


def test_an_idea_reaches_the_band_but_never_the_settings(studio):
    studio.playing, studio.leader.now = "playing", 7
    studio.talk.apply({"idea": clean_idea({"idea": "riff", "bars": 4, "figure": [{"beat": 0, "step": 0}, {"beat": 1.5, "step": 3}]})})
    assert studio.sent[-1][1]["idea"] == ["riff", 8, 4, [[0.0, 0], [1.5, 3]]]
    assert "idea" not in studio.state()["tweaks"] and not studio.tweaks["idea"]


def test_building_over_minutes_leaves_his_own_knob_alone(studio, monkeypatch):
    t = [0.0]
    monkeypatch.setattr("backend.bandbox.talk.time.monotonic", lambda: t[0])
    studio.talk.apply({"build": (2, 0.3)})
    t[0] = 60
    studio.talk.bar(1)
    assert studio.sent[-1][1]["energy"] == pytest.approx(0.15) and studio.tweaks["energy"] == 0
    studio.talk.stopped()
    assert studio.talk.lift == 0


def test_the_model_failing_changes_nothing(studio, monkeypatch):
    async def go():
        async def no(job):
            raise PermissionError("No answer from Gemini.")
        monkeypatch.setattr(studio.talk, "_model", no)
        before = studio.talk.setup()
        studio.talk.ask("something dark")
        await studio.talk._task
        assert studio.talk.setup() == before and studio.talk.said[-1]["trouble"]
    asyncio.run(go())


def test_every_note_he_plays_is_in_the_report(tmp_path):
    x = Leader(tmp_path, lambda m: None, lambda: None)
    x.hearing.add([{"k": "bar", "t": 10, "bar": 0, "at": 10.0, "spb": 0.5, "meter": 4}, {"k": "in", "t": 10.5, "raw": [144, 60, 80]}, {"k": "in", "t": 10.6, "raw": [176, 64, 127]},
                   {"k": "on", "t": 10.5, "slot": "bass", "pitch": 38, "id": 4}, {"k": "in", "t": 11.0, "raw": [128, 60, 0]}, {"k": "in", "t": 11.96, "raw": [144, 63, 50]},
                   {"k": "bar", "t": 12, "bar": 1, "at": 12.0, "spb": 0.5, "meter": 4}])
    assert x.report({"tune": "X"})["music"] == [{"bar": 1, "he": ["1.00 C4 80 1.00"], "pedal": ["1.20 down"], "bass": ["1.00 D2"]}, {"bar": 2, "he": ["-0.08 Eb4 50 held"]}]


def test_a_phrase_that_grows_is_one_phrase():
    p = Phrases()
    p.hear(3, [[0.0, 60], [0.5, 63], [1.5, 67]], 4)
    p.hear(4, [[0.0, 60], [0.5, 63], [1.5, 67], [3.0, 62]], 4)
    assert len(p.all) == 1 and p.told(8)[0]["shape"] == "arch" and p.told(8)[0]["melody"] == "0:C4 0.5:Eb4 1.5:G4 3:D4"


def test_how_often_it_starts_something_is_his_to_say(tmp_path):
    x = Leader(tmp_path, lambda m: None, lambda: None)
    x._last_idea = 8
    x.director = NORMAL | {"initiative": 100}
    assert x._may(16)
    x.director = NORMAL | {"initiative": 35}
    assert not x._may(24) and x._may(40)
    x.director = NORMAL | {"initiative": 0}
    assert not x._may(999)


def test_a_jazz_trio_does_not_play_rock_and_nothing_starts_unasked(studio):
    found = find(studio.library.index(), "blackbird")
    studio.talk.line("you", "set up blackbird like mehldau")
    studio.talk.take({"say": "", "song_id": found[0][0], "trio": "mehldau", "transport": "start"}, found)
    assert studio.genre == "even-eighths" and studio.playing == "stopped"


def test_a_style_with_its_own_groove_keeps_it(tmp_path):
    x = Leader(tmp_path, lambda m: None, lambda: None)
    x.advice = {"energy": 0, "busy": 0, "chords": 1, "fills": 1, "answers": 1, "bass": "walk", "drums": "ride", "trade": 0}
    mine = {"energy": 0, "busy": 0, "chords": 1, "fills": 1, "answers": 1, "bass": "auto", "drums": "auto", "trade": 0}
    assert x.over(mine)["bass"] == "walk"
    x.groove = True
    assert x.over(mine)["bass"] == "auto"


def test_what_he_says_decides_key_start_and_style(studio):
    found = find(studio.library.index(), "autumn leaves blackbird")
    ids = {r[1]: r[0] for r in found}
    studio.talk.line("you", "play blackbird by mehldau")
    studio.talk.take({"say": "", "song_id": ids["Blackbird"], "trio": "mehldau", "key": "C"}, found)
    assert studio.shift == 0 and studio.sent[-1][0] == "play" and studio.bpm == studio.library.get(ids["Blackbird"])["bpm"]
    studio.playing = "stopped"
    studio.talk.line("you", "set up a 7/8 bossa nova")
    studio.talk.take({"say": "", "original": {"title": "Odd", "meter": 7, "bars": ["Cm9", "Fm9"]}}, [])
    assert studio.genre == "bossa" and studio.bpm > 200 and studio.playing == "stopped"


def test_a_dull_figure_gives_way_to_his_own_phrase(tmp_path):
    from backend.engine.ideas import swung
    x = Leader(tmp_path, lambda m: None, lambda: None)
    dull = {"kind": "riff", "bars": 4, "phrase": "", "change": "as_is", "figure": [[0.0, 0], [1.0, 2], [2.0, 4], [3.0, 7]]}
    x.begin(dull, 8, line=x._write("", ""))
    assert [q for q, _ in x.idea[3]] == [0.0, 0.5, 2.0, 2.5] and swung(((0.5, 1), (2.0, 3), (3.0, 1)))[1][0] == 2.0
    x.phrases.hear(2, [[1.5, 62], [2.0, 65], [3.5, 69]], 4)
    x.begin(dull, 16, line=x._write("", ""))
    assert x.idea[3] == ((1.5, 0), (2.0, 3), (3.5, 7))


def test_a_link_gives_tune_key_tempo_and_swing(studio):
    from backend.bandbox.talk import video_of
    assert video_of("https://youtu.be/KKs2SnpQdW4?si=x") == video_of("youtube.com/watch?list=1&v=KKs2SnpQdW4") == "https://www.youtube.com/watch?v=KKs2SnpQdW4"
    title = "Don't Know Why (Norah Jones) - Joshua Domfeh Transcription"
    found = find(studio.library.index(), title)
    chart = studio.library.get(found[0][0])
    heard = {"bpm": 88, "bars": chart["bars"], "swing": 0.62, "title": title, "key": "Bb"}
    studio.talk.take(studio.talk.match({"say": "", "style": "slow-swing", "tempo": 200, "transport": "start"}, found, found[0], heard, {"tempo": 86}), found)
    assert studio.song["title"] == "Don't Know Why" and studio.bpm == 88 and studio.tweaks["swing"] == 0.62 and studio.shift == 0 and studio.playing == "stopped"


def test_a_link_to_an_unknown_tune_uses_the_changes_that_were_heard(studio):
    heard = {"bpm": 100, "meter": 4, "bars": ["Dm7", "G7", "Cmaj7", "A7"], "swing": None, "title": "Something New", "key": "C", "genre": "ballad"}
    studio.talk.take(studio.talk.match({"say": ""}, [], None, heard, {}), [])
    assert studio.song["title"] == "Something New" and studio.song["bars"] == heard["bars"] and studio.bpm == 100


@pytest.mark.parametrize("place", [0.5, 0.58, 0.66])
def test_swing_is_measured_from_the_onsets(place):
    import numpy as np
    from backend.bandbox.listen import swing_of
    beats = np.arange(40) * 50
    on = np.zeros(2000)
    on[beats] = 5
    on[(beats + round(place * 50)).clip(0, 1999)] = 3
    assert swing_of(on, beats) == pytest.approx(place, abs=0.025)


def test_a_recording_is_laid_along_its_chart():
    from backend.bandbox.recording import lay
    chart = ["Cmaj7", "Am7", "Dm7", "G7", "Em7", "A7", "Fmaj7", "Fm7", "Cmaj7 A7", "Dm7 G7"]
    up = {"C": "D", "A": "B", "D": "E", "G": "A", "E": "Gb", "F": "G"}
    heard = [" ".join(up[c[0]] + c[1:] for c in b.split()) for b in chart[2:] + chart + chart]
    x = lay(chart, heard)
    assert (x.shift, x.times, x.alike) == (2, 1.0, 1.0) and x.path[:9] == [2, 3, 4, 5, 6, 7, 8, 9, 0]
    twice = [h for b in chart * 2 for h in (b.split() * 2)[:2]]
    assert lay(chart, twice).times == 0.5 and lay(chart, twice).shift == 0


def test_a_melody_is_heard_in_plain_sound():
    import numpy as np
    from backend.bandbox.listen import SR, melody_of, onsets, MELODY
    tune, x = [72, 76, 79, 77, 74, 71, 72, 79] * 3, []
    t = np.arange(int(0.4 * SR)) / SR
    for p in tune:
        note = lambda k: sum(np.sin(2 * np.pi * h * 440 * 2 ** ((k - 69) / 12) * t) / h ** 2 for h in (1, 2, 3)) * np.exp(-5 * t)
        x.append(note(p) + 0.5 * note(48) + 0.4 * note(64))
    x = np.concatenate(x).astype(np.float32)
    got = [p for _, p, _ in melody_of(x, onsets(x), **MELODY)]
    assert sum(a == b for a, b in zip(got[-20:], tune[-20:])) >= 16


def test_a_rehearsal_with_a_recording_is_silent_and_in_the_tune(studio):
    from backend.bandbox.playalong import rehearse, report
    from backend.bandbox.recording import lay
    song = studio.library.get("autumn-leaves")
    n = 16
    heard = {"bpm": 120, "meter": 4, "bars": song["bars"][:n], "beats": [1 + 0.5 * i for i in range(n * 4 + 1)], "swing": 0.6, "swing_half": [None, None],
             "melody": [[1 + 0.5 * i, 72, 0.3] for i in range(0, 60, 3)]}
    laid = lay(song["bars"], heard["bars"])
    r = report(song, heard, laid, rehearse(song, heard, laid, "medium-swing", {}, {}))
    assert r["tempo"] == 120 and r["key_moved"] == 0 and r["chord_roots_that_agree"] == 1 and r["bass_fits_the_recording"] > 0.8 and r["band_notes"]["drums"] > 50
