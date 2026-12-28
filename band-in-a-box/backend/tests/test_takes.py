"""Takes: nothing the pianist or the band did may be lost, moved or made up."""
import json
import random
import time
from collections import Counter

import mido
import pytest

from backend.bandbox.takes import TPB, TakeBuffer, human_events, load, save, to_midi


class Source:
    """Stands in for the band process: numbers the items."""

    def __init__(self, t: float = 1000.0, wall: float = 1.7e9) -> None:
        self.n, self.items = 0, []
        self("epoch", t, wall=wall, version="test")

    def __call__(self, k: str, t: float, **data) -> dict:
        self.items.append({"n": self.n, "k": k, "t": t, **data})
        self.n += 1
        return self.items[-1]

    def raw(self, t: float, *raw: int) -> None:
        self("in", t, raw=list(raw))

    def on(self, t: float, key: int, slot: str = "bass", ch: int = 1, **data) -> None:
        self("on", t, **{"slot": slot, "pitch": key, "vel": 80, "out": "synth", "ch": ch, "key": key, "id": None} | data)

    def off(self, t: float, key: int, slot: str = "bass", ch: int = 1) -> None:
        self("off", t, slot=slot, pitch=key, out="synth", ch=ch, key=key)

    def bar(self, at: float, bar: int, bpm: float, meter: int = 4, late: float = 0.0004) -> float:
        """Returns where the next barline is."""
        self("bar", at + late, bar=bar, spb=60 / bpm, meter=meter, beat=0, rev=1, at=at)
        return at + meter * 60 / bpm


def taken(src: Source, **options) -> dict:
    buf = TakeBuffer(**options)
    buf.add(src.items)
    return buf.snapshot()


def read(midi: mido.MidiFile) -> dict[str, list[tuple[float, int, mido.Message]]]:
    """Track name -> (seconds, tick, message), timed by the file's own tempo map alone."""
    tempos, tick = [], 0
    for m in midi.tracks[0]:
        tick += m.time
        if m.type == "set_tempo":
            tempos.append((tick, m.tempo))
    assert tempos[0][0] == 0

    def seconds(at: int) -> float:
        total = 0.0
        for (a, us), (b, _) in zip(tempos, [*tempos[1:], (at, 0)]):
            if at > a:
                total += (min(at, b) - a) * us / 1e6 / midi.ticks_per_beat
        return total

    out = {}
    for track in midi.tracks:
        tick, got = 0, []
        for m in track:
            tick += m.time
            got.append((seconds(tick), tick, m))
        assert track.name not in out
        out[track.name] = got
    return out


def barlines(midi: mido.MidiFile) -> set[int]:
    """Every barline, from the time signatures alone."""
    signs, tick = [], 0
    for m in midi.tracks[0]:
        tick += m.time
        if m.type == "time_signature":
            signs.append((tick, m.numerator * TPB * 4 // m.denominator))
    lines = set()
    for (a, length), b in zip(signs, [s[0] for s in signs[1:]] + [tick + 1]):
        assert b == tick + 1 or (b - a) % length == 0        # a meter only changes on a barline
        lines |= set(range(a, b, length))
    return lines


def notes(track) -> list[tuple[float, float, int]]:
    """(on, off, key); fails on a hanging or a double note-off."""
    held, out = {}, []
    for t, _, m in track:
        if m.type == "note_on" and m.velocity:
            assert (m.channel, m.note) not in held
            held[m.channel, m.note] = t
        elif m.type in ("note_on", "note_off"):
            out.append((held.pop((m.channel, m.note)), t, m.note))
    assert not held
    return sorted(out)


# ----- as it was played ------------------------------------------------------------------------

def test_every_byte_and_float_survives(tmp_path):
    rng, src, sent, t = random.Random(1), Source(), [], 1000.0
    kinds = [(0x90, 60, 77), (0x90, 60, 0), (0xB0, 64, 127), (0xB0, 64, 31), (0xE0, 3, 99), (0x92, 61, 1), (0x82, 61, 40), (0xC0, 5),
             (0xD0, 88), (0xA0, 60, 12), (0xF0, 0x33, 1, 2, 3, 0xF7), (0xB0, 64, 0), (0xF8,), (0xFE,)]
    for _ in range(50):
        for raw in kinds:
            t += rng.random() / 7
            src.raw(t, *raw)
            sent.append((t, bytes(raw)))
    take = taken(src)
    path = save(take, tmp_path, "All the bytes")
    assert load(path) == load(path / "take.json") == take
    assert human_events(load(path)) == sent
    piano = read(mido.MidiFile(path / "take.mid"))["Piano (as played)"]
    got = [(s, bytes(m.bytes())) for s, _, m in piano if not m.is_meta]
    want = [(at - 1000, raw) for at, raw in sent if raw[0] < 0xF8]
    assert [raw for _, raw in got] == [raw for _, raw in want]           # and velocity 0 stays a note-on
    assert max(abs(a - b) for (a, _), (b, _) in zip(got, want)) < 0.5 / TPB


def test_times_hold_across_tempos_and_meters():
    src, at, want = Source(), 1003.21, []
    rng = random.Random(2)
    for i, (bpm, meter) in enumerate([(133, 4)] * 40 + [(287, 4)] * 60 + [(61, 3)] * 9 + [(97, 5)] * 20):
        start, at = at, src.bar(at, i, bpm, meter)
        for t in sorted(rng.uniform(start + 0.0005, at) for _ in range(8)):
            want.append((t - 1000, 60 / bpm / TPB))
            src.raw(t, 0xB0, 1, 7)
    midi = to_midi(taken(src))
    tracks, lines = read(midi), barlines(midi)
    got = [s for s, _, m in tracks["Piano (as played)"] if not m.is_meta]
    assert len(got) == len(want)
    assert max(abs(g - w) / tick for g, (w, tick) in zip(got, want)) < 0.6            # ticks of that bar's tempo
    assert len(lines) >= 129
    assert_bars_on_barlines(taken(src))
    tempos = [m.tempo for _, _, m in tracks["Band Box"] if m.type == "set_tempo"]
    assert len(tempos) < 60                                              # not one for every bar


def assert_bars_on_barlines(take: dict) -> None:
    midi = to_midi(take)
    probe = {**take, "items": sorted([*take["items"], *({"k": "in", "t": i["at"], "raw": [0xB0, 9, 9]} for i in take["items"] if i["k"] == "bar")],
                                     key=lambda i: i["t"])}
    ticks = [tick for _, tick, m in read(to_midi(probe))["Piano (as played)"] if m.type == "control_change" and m.control == 9]
    assert ticks and set(ticks) <= barlines(midi)
    assert len(set(ticks)) == len(ticks)


@pytest.mark.parametrize("lead", [0.0, 0.004, 0.3, 1.1, 2.0, 9.77, 200.123])
def test_intro_before_the_band(lead):
    src = Source()
    src.raw(1000.0, 0x90, 60, 70)
    src.raw(1000.0 + lead * 0.7, 0x80, 60, 0)
    at = 1000.0 + lead
    for i in range(8):
        at = src.bar(at, i, 140)
    take = taken(src)
    assert_bars_on_barlines(take)
    (a, b, _), = notes(read(to_midi(take))["Piano (as played)"])
    assert a == 0 and b == pytest.approx(lead * 0.7, abs=0.001)


def test_solo_piano_without_a_band():
    src = Source()
    src.raw(1001.0, 0x90, 60, 70)
    src.raw(1002.5, 0x80, 60, 0)
    take = taken(src)
    tracks = read(to_midi(take))
    assert take["complete"] and list(tracks) == ["Band Box", "Piano (as played)"]
    assert notes(tracks["Piano (as played)"]) == [(1.0, 2.5, 60)]
    assert [m.tempo for _, _, m in tracks["Band Box"] if m.type == "set_tempo"] == [500_000]


def test_seek_stop_and_start_again():
    src, at = Source(), 1000.5
    for bar in (0, 1, 2, 17, 18, 3):                                     # numbers jump, the time does not
        src.on(at + 0.001, 40)
        src.off(at + 0.5, 40)
        at = src.bar(at, bar, 120)
    midi = to_midi(taken(src))
    tempos = [m.tempo for _, _, m in read(midi)["Band Box"] if m.type == "set_tempo"]
    assert tempos == [500_000]                                           # one tempo throughout, lead-in and all
    src("stopped", at)
    for pause in (0.2, 1.3, 11.7):                                       # each time a new grid
        at += pause
        for bar in range(3):
            at = src.bar(at, bar, 93, 3)
    assert_bars_on_barlines(taken(src))


# ----- the window -----------------------------------------------------------------------------------

def test_what_was_down_at_the_start_is_remembered():
    src = Source()
    src("cmd", 1000.1, c={"op": "chart", "bars": ["old"]})
    src("cmd", 1000.2, c={"op": "play", "bpm": 120, "seed": 5, "strips": [{"slot": "bass", "name": "Bass"}, {"slot": "keys", "name": "Rhodes"}]})
    src("cmd", 1000.3, c={"op": "tweaks", "busy": 0.1})
    src("cmd", 1000.4, c={"op": "chart", "bars": ["A"]})
    src("cmd", 1000.5, c={"op": "chart", "bars": ["B"]})
    src("cmd", 1000.6, c={"op": "tempo", "bpm": 130})
    src.raw(1001, 0x90, 60, 70)
    src.raw(1001, 0x90, 64, 70)
    src.raw(1002, 0xB0, 64, 127)
    src.raw(1002, 0xB0, 67, 127)
    src.raw(1003, 0x90, 64, 0)
    src.raw(1003, 0xB0, 67, 0)
    src.on(1004, 43)
    src.on(1004, 55, "keys", 2)
    src("planned", 1004, id=8, slot="bass", pitch=44, vel=70, at=1012.0, dur=0.4, bar=3, layer="walk")
    src.bar(1005, 2, 120)
    src.raw(1011, 0x90, 72, 50)
    src.off(1012, 43)
    src.raw(1014, 0x80, 60, 9)
    src("cmd", 1015, c={"op": "stop"})
    src.raw(1020, 0xB0, 64, 0)
    take = taken(src, seconds=10)
    c = take["context"]
    assert take["complete"] and take["problems"] == [] and c["doubt"] == {}          # ageing is normal
    assert take["t0"] == 1011 and take["seconds"] == 9 and take["items"][0]["raw"] == [0x90, 72, 50]
    assert c["epoch"]["wall"] == 1.7e9 and c["play"]["c"]["seed"] == 5
    assert [x["c"]["op"] for x in c["cmds"]] == ["tweaks", "chart", "tempo"] and c["cmds"][1]["c"]["bars"] == ["B"]
    assert c["bar"]["bar"] == 2 and [p["id"] for p in c["planned"]] == [8]
    assert [k["raw"][1] for k in c["keys"]] == [60] and [k["raw"] for k in c["controls"]] == [[0xB0, 64, 127]]
    tracks = read(to_midi(take))
    assert set(tracks) == {"Band Box", "Piano (as played)", "Bass", "Rhodes (keys)"}
    piano = notes(tracks["Piano (as played)"])
    assert [(k, round(a, 2), round(b, 2)) for a, b, k in piano] == [(60, 0, 3), (72, 0, 9)]
    assert [round(x, 2) for x in notes(tracks["Bass"])[0][:2]] == [0, 1]
    assert [round(x, 2) for x in notes(tracks["Rhodes (keys)"])[0][:2]] == [0, 9]     # never let go: ends with the take


def test_hours_of_knobs_stay_small():
    src = Source()
    src("cmd", 1000, c={"op": "play"})
    for i in range(20_000):
        src("cmd", 1000 + i, c={"op": "strip", "slot": "bass" if i % 2 else "keys", "volume": i % 128})
    cmds = taken(src, seconds=10)["context"]["cmds"]
    assert len(cmds) < 300
    assert cmds[-1]["c"]["volume"] == (20_000 - 12) % 128


def test_missing_items_are_owned_up_to():
    src = Source()
    for i in range(10):
        src.raw(1000 + i, 0xB0, 1, i)
    assert taken(src)["complete"]
    del src.items[4:7]
    src("lost", 1010, count=12)
    buf = TakeBuffer(seconds=60)
    buf.add(src.items)
    take = buf.snapshot()
    assert not take["complete"] and {p["why"]: p["count"] for p in take["problems"]} == {"gap": 3, "lost": 12}
    assert not buf.info()["complete"]
    src.items.clear()
    src.raw(1100, 0xB0, 1, 1)                                            # long after: this window has it all
    buf.add(src.items)
    take = buf.snapshot()
    assert take["complete"] and take["context"]["doubt"] == {"gap": 3, "lost": 12}


def test_a_full_buffer_says_so():
    src = Source()
    src.raw(1000, 0x90, 50, 50)
    for i in range(200):
        src.raw(1000 + i / 100, 0xB0, 1, i % 128)
    take = taken(src, limit=100)
    assert len(take["items"]) == 100 and not take["complete"]
    assert [(p["why"], p["count"]) for p in take["problems"]] == [("limit", 102)]
    assert [k["raw"][1] for k in take["context"]["keys"]] == [50]


def test_a_new_band_process_is_a_new_take():
    first = Source(1000, wall=5000)
    first.raw(1001, 0x90, 60, 70)
    buf = TakeBuffer(seconds=60)
    buf.add(first.items)
    second = Source(3, wall=5010)                                        # its clock starts elsewhere
    second.raw(4, 0x90, 61, 70)
    buf.add(second.items)
    take = buf.snapshot()
    assert take["items"] == second.items and take["t0"] == 3 and take["context"]["keys"] == []
    assert [(p["why"], p["count"]) for p in take["problems"]] == [("restart", 2)]
    second.items.clear()
    second.raw(70, 0x80, 61, 0)
    buf.add(second.items)
    assert buf.snapshot()["complete"]                                    # the old one is out of the window


def test_clear_and_info():
    buf, src = TakeBuffer(), Source()
    assert buf.info() == {"seconds": 0.0, "notes": 0, "complete": True, "problems": []}
    assert buf.snapshot()["items"] == [] and to_midi(buf.snapshot()).tracks
    src("cmd", 1000, c={"op": "play"})
    src.raw(1001, 0x90, 60, 70)
    src.raw(1002, 0x90, 60, 0)
    src.raw(1003, 0x90, 62, 70)
    src.on(1003, 40)
    buf.add(src.items)
    assert buf.info()["notes"] == 2 and buf.info()["seconds"] == 3
    buf.clear()
    assert buf.info()["notes"] == 0
    src.items.clear()
    src.raw(1004, 0x80, 62, 0)
    buf.add(src.items)
    take = buf.snapshot()
    assert take["complete"] and len(take["items"]) == 1 and take["context"]["play"]
    assert [k["raw"][1] for k in take["context"]["keys"]] == [62]


# ----- the files --------------------------------------------------------------------------------------

def test_never_overwrites(tmp_path):
    take = taken(Source())
    paths = [save(take, tmp_path / "takes", "Été: Blue / Bossa!") for _ in range(3)]
    assert [p.name.split("_")[2] for p in paths] == ["ete-blue-bossa", "ete-blue-bossa-2", "ete-blue-bossa-3"]
    assert all(sorted(f.name for f in p.iterdir()) == ["take.json", "take.mid"] for p in paths)
    assert save(take, tmp_path, "../..").parent == tmp_path              # a title is never a path


def test_load_refuses_what_it_does_not_know(tmp_path):
    take, file = taken(Source()), tmp_path / "take.json"
    for wrong in ({**take, "version": 2}, {**take, "schema": "x"}, []):
        file.write_text(json.dumps(wrong))
        with pytest.raises(ValueError):
            load(file)


def test_no_hanging_or_double_notes():
    src = Source()
    src.raw(1000.1, 0x90, 60, 70)
    src.raw(1000.2, 0x90, 61, 70)
    src("in_lost", 1001)
    src("in_open", 1002, name="Nord")
    src.raw(1003, 0x90, 60, 70)
    src.off(1000.4, 40)                                                  # nothing was on
    src.on(1000.5, 40)
    src.on(1000.7, 40, pitch=52)                                         # two of its notes on one key
    src.off(1000.9, 40)
    src.off(1001.0, 40)
    src.on(1001.5, 41)
    src("panic", 1002)
    src.off(1002.1, 41)
    src.on(1004, 45)
    tracks = read(to_midi(taken(src)))
    assert len(notes(tracks["Piano (as played)"])) == 3
    assert [k for *_, k in notes(tracks["Bass"])] == [40, 40, 41, 45]
    assert all(b > a for a, b, _ in notes(tracks["Bass"]))


def test_only_what_was_really_played_is_in_the_midi():
    src = Source()
    for i, why in enumerate((None, "late", "shaped", "muted", "cancelled")):
        src("planned", 1000 + i, id=i, slot="drums", pitch=38, vel=90, at=1000.5 + i, dur=0.1, bar=0, layer="comp")
        if why:
            src("dropped", 1000.5 + i, id=i, why=why)
        else:
            src.on(1000.52, 40, "drums", 9, pitch=38, vel=71, id=i)
            src.off(1000.62, 40, "drums", 9)
    take = taken(src)
    assert Counter(i["k"] for i in take["items"]) == {"epoch": 1, "planned": 5, "dropped": 4, "on": 1, "off": 1}
    (on, off), = [[(s, m) for s, _, m in read(to_midi(take))["Drums"] if not m.is_meta]]
    assert on[0] == pytest.approx(0.52, abs=0.001) and (on[1].channel, on[1].note, on[1].velocity) == (9, 40, 71)


def test_five_busy_minutes(tmp_path):
    src = Source()
    for i in range(120_000):                                             # 400 seconds: some of it ages out
        src.raw(1000 + i / 300, 0x90, 40 + i // 2 % 40, 0 if i % 2 else 64)
    buf = TakeBuffer()
    began = time.perf_counter()
    for i in range(0, len(src.items), 10):
        buf.add(src.items[i:i + 10])
    assert time.perf_counter() - began < 2
    take = buf.snapshot()
    assert take["complete"] and 90_000 <= len(take["items"]) <= 90_002
    assert load(save(take, tmp_path, "busy")) == take
