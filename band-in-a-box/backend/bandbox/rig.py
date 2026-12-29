"""The whole band in Logic: which track plays what, on which port and channel, with which
of Logic's patches. The project is built from this table, and
the mixer sends by it, so the two cannot disagree.

A channel from 0 to 15 is on the port "Live Band", from 16 to 31 on "Live Band 2", from 32 on "Live Band 3".
An instrument is only sent to when it is known to have a track (``logic_rig`` in the
settings): a track that is not there would be silence.
"""
from __future__ import annotations

from typing import NamedTuple

from ..engine.band_output import PORT_NAME
from ..midi.output_router import MidiOutputRouter

PORTS = (PORT_NAME, PORT_NAME + " 2", PORT_NAME + " 3")


class Instrument(NamedTuple):
    name: str                    # of the track
    channel: int                 # 0..47
    patch: str                   # in Logic's library
    octave: int = 0              # what has to be added to sound where it is written


RIG: dict[str, Instrument] = {
    "piano": Instrument("Concert Grand - Aaron Playing", 0, "Studio Grand"),
    "upright": Instrument("Upright Bass", 1, "Coffee Shop Monstera", 1),
    "comp-piano": Instrument("Band Piano", 2, "Steinway Grand Piano"),
    "jazz-guitar": Instrument("Jazz Guitar", 3, "Sampler: Warm Electric"),
    "strings": Instrument("Strings", 4, "Studio Strings"),
    "vibes": Instrument("Vibraphone", 5, "Vibraphone"),
    "rhodes": Instrument("Rhodes", 6, "Classic Suitcase Mk IV"),
    "percussion": Instrument("Percussion", 7, "Latin"),
    "nylon": Instrument("Nylon Guitar", 8, "Classical Acoustic Guitar"),
    "brushes": Instrument("Brush Kit", 9, "Speakeasy+"),
    "swirl": Instrument("Brush Swirl", 10, "Vigilante Brush Swirl"),
    "electric-bass": Instrument("Electric Bass", 11, "Vintage Soul"),
    "sticks": Instrument("Stick Kit", 12, "Bluebird"),
    "organ": Instrument("Jazz Organ", 13, "Jazz Organ"),
    "horns": Instrument("Horn Section", 14, "Strivers' Row"),
    "pad": Instrument("Warm Pad", 15, "Classic Analog Pad"),
    "clean-guitar": Instrument("Clean Guitar", 16, "Sampler: Vintage Strat"),
    "steel-guitar": Instrument("Steel Guitar", 17, "Acoustic Guitar"),
    "tenor": Instrument("Tenor Sax", 18, "Studio Tenor Sax 1"),
    "trumpet": Instrument("Trumpet", 19, "Studio Trumpet 1"),
    "clarinet": Instrument("Clarinet", 20, "Clarinet Solo"),
    "flute": Instrument("Flute", 21, "Flute Solo"),
    "choir": Instrument("Choir", 22, "Gospel Ensemble"),
    "clavinet": Instrument("Clavinet", 23, "70s Funk Clav"),
    "synth-bass": Instrument("Synth Bass", 24, "Deep Synth Bass"),
    "machine": Instrument("Drum Machine", 25, "Roland TR-909"),
    "drive-guitar": Instrument("Drive Guitar", 26, "Hard Rock"),
    "accordion": Instrument("Accordion", 27, "Tango Accordion"),
    "fiddle": Instrument("Fiddle", 28, "Sampler: Irish Fiddle"),
    "trombone": Instrument("Trombone", 29, "Studio Trombone 1"),
    "old-piano": Instrument("Old Upright Piano", 30, "Vintage Upright"),
    "marimba": Instrument("Marimba", 31, "Marimba"),
    "banjo": Instrument("Banjo", 32, "Sampler: Bluegrass Banjo"),
    "tuba": Instrument("Tuba", 33, "Tuba"),
    "wurlitzer": Instrument("Wurlitzer", 34, "Wurlitzer Classic"),
    "alto": Instrument("Alto Sax", 35, "Studio Alto Sax 1"),
}
FIRST = frozenset({"piano", "upright", "brushes", "swirl"})      # what "Live Band.logicx" has always had
DRUMS = ("brushes", "sticks", "machine", "percussion")

# (slot, General MIDI program) -> who plays it. Else the slot's usual instrument.
PLAYS = {("bass", 33): "electric-bass", ("bass", 34): "electric-bass", ("bass", 16): "organ", ("bass", 38): "synth-bass", ("bass", 58): "tuba",
         ("drums", 40): "brushes", ("drums", 24): "machine", ("drums", 25): "machine", ("drums", 26): "machine",
         ("keys", 3): "old-piano", ("keys", 4): "rhodes", ("keys", 5): "wurlitzer", ("keys", 7): "clavinet", ("keys", 16): "organ", ("keys", 17): "organ", ("keys", 18): "organ",
         ("guitar", 24): "nylon", ("guitar", 25): "steel-guitar", ("guitar", 27): "clean-guitar", ("guitar", 28): "clean-guitar", ("guitar", 29): "drive-guitar", ("guitar", 105): "banjo",
         ("pad", 21): "accordion", ("pad", 53): "choir", ("pad", 66): "tenor", ("pad", 89): "pad",
         ("lead", 12): "marimba", ("lead", 65): "alto", ("lead", 22): "clarinet", ("lead", 57): "trombone", ("lead", 59): "trumpet", ("lead", 61): "horns", ("lead", 66): "tenor", ("lead", 71): "clarinet",
         ("lead", 73): "flute", ("lead", 110): "fiddle"}
USUAL = {"piano": "piano", "bass": "upright", "drums": "sticks", "keys": "comp-piano", "keys2": "comp-piano", "guitar": "jazz-guitar", "pad": "strings", "lead": "vibes", "perc": "percussion"}


# What a sound check plays, over and over. A low E for a bass, a C chord for the others.
CHECK = {"brushes": (36, 38, 51), "sticks": (36, 38, 51), "machine": (36, 38, 42), "percussion": (62, 63, 64), "swirl": (108, 109),
         "upright": (28, 35, 40), "electric-bass": (28, 35, 40), "synth-bass": (28, 35, 40), "tuba": (28, 35, 40)}


def player_of(slot: str, program: int, have: frozenset[str] | set[str] = FIRST) -> str:
    """Who in Logic plays this part. A kit that has no track yet is played on the brush kit,
    as it was before there were others."""
    want = PLAYS.get((slot, program), USUAL.get(slot, "comp-piano"))
    if want not in have and slot in ("bass", "drums"):
        return "upright" if slot == "bass" else "brushes"
    return want


class Ports:
    """The MIDI ports as one with 48 channels. Those after the first are only opened when needed."""

    def __init__(self) -> None:
        self._ports: list[MidiOutputRouter] = []

    def open(self, how_many: int) -> bool:
        for name in PORTS[len(self._ports):how_many]:
            router = MidiOutputRouter()
            if not router.open_virtual(name):
                return False
            self._ports.append(router)
        return True

    def _port(self, channel: int) -> tuple[MidiOutputRouter | None, int]:
        n, ch = divmod(channel, 16)
        return (self._ports[n] if n < len(self._ports) else None), ch

    def note_on(self, key: int, velocity: int, channel: int = 0) -> None:
        port, ch = self._port(channel)
        if port is not None:
            port.note_on(key, velocity, channel=ch)

    def note_off(self, key: int, channel: int = 0) -> None:
        port, ch = self._port(channel)
        if port is not None:
            port.note_off(key, channel=ch)

    def control_change(self, control: int, value: int, channel: int = 0) -> None:
        port, ch = self._port(channel)
        if port is not None:
            port.control_change(control, value, channel=ch)

    def all_notes_off(self, channel: int = 0) -> None:
        port, ch = self._port(channel)
        if port is not None:
            port.all_notes_off(channel=ch)

    def close(self) -> None:
        for port in self._ports:
            port.close()
        self._ports = []


__all__ = ["CHECK", "DRUMS", "FIRST", "Instrument", "PLAYS", "PORTS", "Ports", "RIG", "USUAL", "player_of"]
