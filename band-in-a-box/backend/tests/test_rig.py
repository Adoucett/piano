"""Band Box: the whole band in Logic, everybody on a track of his own."""
from backend.bandbox.mixer import Mixer, Strip, strips_for
from backend.bandbox.rig import FIRST, RIG, Ports, player_of
from backend.bandbox.studio import Studio
from backend.engine.genres import GENRES


def test_everybody_in_every_style_has_a_track():
    assert sorted(i.channel for i in RIG.values()) == list(range(36))
    for g in GENRES.values():
        for s in strips_for(g, True, RIG):
            assert s.out == "logic" and player_of(s.slot, s.program, RIG.keys()) in RIG
        busy = [player_of(s.slot, s.program, RIG.keys()) for s in strips_for(g, True, RIG) if s.on]
        if g.id == "soul-jazz":
            busy.remove("organ")                                  # one organist: the bass is his left hand
        assert len(busy) == len(set(busy)), (g.id, busy)         # two players on one track would cut each other off


def test_the_old_project_is_played_as_before():
    m = Mixer()
    bass, sticks = Strip("bass", program=33, out="logic"), Strip("drums", program=0, out="logic")
    assert m._where(bass, 40) == ("logic", 1, 52) and m._where(sticks, 86) == ("logic", 9, 86) and m._where(sticks, 108) == ("logic", 10, 108)
    assert m._ports_needed() == 1


def test_a_full_band_goes_to_its_own_tracks():
    m = Mixer()
    m.rig = frozenset(RIG)
    assert m._ports_needed() == 3
    assert m._where(Strip("drums", program=0, out="logic"), 86) == ("logic", RIG["sticks"].channel, 38)
    assert m._where(Strip("drums", program=0, out="logic"), 108) is None
    assert m._where(Strip("lead", program=73, out="logic"), 72)[1] == RIG["flute"].channel


def test_the_second_port_has_the_channels_from_sixteen():
    class Port:
        def __init__(self): self.sent = []
        def note_on(self, key, velocity, channel): self.sent.append((key, channel))
    p = Ports()
    p._ports = [Port(), Port()]
    p.note_on(60, 80, channel=3)
    p.note_on(61, 80, channel=19)
    assert p._ports[0].sent == [(60, 3)] and p._ports[1].sent == [(61, 3)]


def test_telling_the_studio_moves_everybody_and_is_remembered(tmp_path):
    s = Studio(tmp_path, silent=True)
    s._heard({"ev": "logic", "on": True})
    s.do({"do": "strip", "slot": "keys", "set": {"out": "synth"}})
    s.do({"do": "logic_rig", "who": list(RIG)})
    assert {x.out for x in s.strips} == {"logic"}
    s._write_settings()
    assert Studio(tmp_path, silent=True).rig == frozenset(RIG) > FIRST


def test_a_sound_check_plays_only_that_instrument_and_lets_go():
    import asyncio
    class Port:
        def __init__(self): self.sent = []
        def open(self, n): self.sent.append(("open", n)); return True
        def note_on(self, key, velocity, channel): self.sent.append(("on", key, channel))
        def note_off(self, key, channel): self.sent.append(("off", key, channel))
    m = Mixer()
    m.prepare = lambda outs: None
    m._router = port = Port()
    assert asyncio.run(m.sound_check("banjo", 0.5)) is None
    assert port.sent == [("open", 3), ("on", 60, 32), ("off", 60, 32)]
