"""The mixer: every instrument of the band, each to Logic or to the built-in sounds.

It has the same ``on`` / ``off`` / ``close`` / ``clock_callbacks`` as
:class:`~backend.engine.band_output.BandOutput`, so ``live_band.play`` can use
either. This one stays open between tunes: ``close`` only silences it.

MIDI channels in Logic (1-based): bass 2, keys 3, guitar 4, pad 5, lead 6,
second keys 7, percussion 8, drums 10, brush swirl 11.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Callable

from ..engine.band_output import (LOGIC_BASS_OCTAVE, LOGIC_TO_GM, PORT_NAME, SWIRL_KEYS, band_is_playing,
                                  logic_is_running)
from ..engine.balance import BALANCE
from ..engine.drummer import RIGHT
from ..engine.genres import BRUSH, Genre
from ..engine.soundfont_loader import soundfont_path
from ..midi.output_router import MidiOutputRouter

log = logging.getLogger(__name__)

SLOTS = ("bass", "drums", "keys", "keys2", "guitar", "pad", "lead", "perc")
LOGIC_CHANNEL = {"piano": 0, "bass": 1, "keys": 2, "guitar": 3, "pad": 4, "lead": 5, "keys2": 6, "perc": 7, "drums": 9, "swirl": 10}
SYNTH_CHANNEL = {"piano": 0, "bass": 1, "keys": 2, "guitar": 3, "pad": 4, "lead": 5, "keys2": 6, "perc": 7, "drums": 9}
GAIN = 0.55                      # for a style nobody has measured


@dataclass
class Strip:
    """One channel of the mixer."""
    slot: str
    name: str = ""
    program: int = 0
    on: bool = True
    solo: bool = False
    volume: int = 100            # 0..127, 100 = as written
    pan: int = 64
    octave: int = 0
    out: str = "synth"           # synth, logic


def strips_for(genre: Genre, logic: bool) -> list[Strip]:
    """The mixer as a genre wants it. Bass and drums go to Logic only where
    the sounds loaded there suit the style."""
    out = "logic" if logic and genre.logic else "synth"
    faders = BALANCE.get(genre.id, {})
    parts = [Strip("bass", "Bass", genre.bass_sound, out=out), Strip("drums", "Drums", genre.kit, out=out),
             *(Strip(p.slot, p.name, p.program, p.on, pan=p.pan) for p in genre.parts)]
    for s in parts:                              # Logic has a balance of its own
        s.volume = int(faders.get(s.slot, 90)) if s.out == "synth" else 100
    return parts


class Mixer:
    def __init__(self, on_note: Callable[[str, int], None] | None = None) -> None:
        self.strips: dict[str, Strip] = {}
        self.on_note = on_note                   # told (slot, velocity) of every note that sounds
        self.silent = False                      # for tests: do everything but make sound
        self._router: MidiOutputRouter | None = None
        self._synth: Any = None
        self._font = 0
        self._gain, self._level = GAIN, 1.0
        self._held: dict[tuple[str, int], tuple[str, int, int]] = {}
        self._count: dict[tuple[str, int, int], int] = {}    # several of our keys can share one

    # ----- opening ----------------------------------------------------------------

    def open(self) -> str | None:
        """Open whatever the strips need. Returns a problem to show, or None."""
        if self.silent:
            return None
        outs = {s.out for s in self.strips.values()}
        if "logic" in outs and self._router is None:
            if band_is_playing():
                return "Another live band is already playing in a terminal. Stop that one first (Ctrl-C there)."
            router = MidiOutputRouter()
            if not router.open_virtual(PORT_NAME):
                return "Could not create the MIDI port for Logic."
            self._router = router
        if "synth" in outs and self._synth is None and not self._open_synth():
            return "The built-in sounds are not available (FluidSynth or its sound file is missing)."
        for s in self.strips.values():
            self._program(s)
        return None

    def _open_synth(self, driver: str | None = "coreaudio") -> bool:
        font = soundfont_path()
        if font is None:
            return False
        try:
            import fluidsynth
            synth = fluidsynth.Synth(gain=self._gain * self._level, samplerate=44100.0)
            synth.setting("synth.polyphony", 256)
            if driver:
                synth.start(driver=driver)
            self._font = synth.sfload(str(font))
            synth.set_reverb(roomsize=0.45, damping=0.35, width=0.8, level=0.35)
            self._synth = synth
            return self._font >= 0
        except Exception:  # noqa: BLE001
            log.exception("built-in sounds")
            return False

    # ----- the strips ---------------------------------------------------------------

    def set_strips(self, strips: list[Strip]) -> str | None:
        """Swap the whole mixer, letting go of anything that is ringing."""
        self.close()
        self.strips = {s.slot: s for s in strips}
        return self.open() if self._synth or self._router else None

    def set_gain(self, genre: Genre, level: float) -> None:
        """How loud the built-in sounds are: the style's own gain, times the master fader."""
        self._gain, self._level = BALANCE.get(genre.id, {}).get("gain", GAIN), level
        if self._synth is not None:
            self._synth.setting("synth.gain", self._gain * self._level)

    def update(self, slot: str, **change: Any) -> str | None:
        s = self.strips.get(slot)
        if s is None:
            return None
        for k, v in change.items():
            if k in Strip.__dataclass_fields__ and k != "slot":
                setattr(s, k, type(getattr(s, k))(v))
        if not self.audible(slot) or "out" in change:
            self._let_go(slot)
        problem = self.open() if "out" in change and (self._synth or self._router) else None
        self._program(s)
        return problem

    def audible(self, slot: str) -> bool:
        s = self.strips.get(slot)
        if s is None:
            return slot == "piano"
        return s.on and (s.solo or not any(x.solo for x in self.strips.values()))

    def _program(self, s: Strip) -> None:
        if self._synth is None or s.out != "synth":
            return
        ch, drums = SYNTH_CHANNEL[s.slot], s.slot in ("drums", "perc")
        self._synth.program_select(ch, self._font, 128 if drums else 0, s.program)
        self._synth.cc(ch, 7, max(0, min(127, s.volume)))
        self._synth.cc(ch, 10, s.pan)
        self._synth.cc(ch, 91, 26 if s.slot == "bass" else 46)

    # ----- notes ----------------------------------------------------------------------

    def on(self, slot: str, pitch: int, velocity: int) -> None:
        if not self.audible(slot):
            return
        s = self.strips.get(slot) or Strip(slot)
        where = self._where(s, pitch)
        if where is None:
            return
        self.off(slot, pitch)
        self._held[slot, pitch] = where
        self._count[where] = self._count.get(where, 0) + 1
        out, ch, key = where
        if out == "logic":                       # a volume message would move Logic's own fader
            velocity = max(1, min(127, round(velocity * s.volume / 100)))
            if self._router is not None:
                self._router.note_on(key, velocity, channel=ch)
        elif self._synth is not None:
            self._synth.noteon(ch, key, velocity)
        if self.on_note is not None:
            self.on_note(slot, velocity)

    def off(self, slot: str, pitch: int) -> None:
        where = self._held.pop((slot, pitch), None)
        if where is None:
            return
        left = self._count.get(where, 1) - 1
        if left > 0:
            self._count[where] = left
            return
        self._count.pop(where, None)
        out, ch, key = where
        if out == "logic" and self._router is not None:
            self._router.note_off(key, channel=ch)
        elif out == "synth" and self._synth is not None:
            self._synth.noteoff(ch, key)

    @staticmethod
    def _where(s: Strip, pitch: int) -> tuple[str, int, int] | None:
        """(output, channel, key) for one of our notes; None if this kit has no such sound."""
        slot = s.slot
        if s.out == "logic":
            if slot == "drums":
                return "logic", LOGIC_CHANNEL["swirl" if pitch in SWIRL_KEYS else "drums"], pitch
            shift = 0 if slot == "perc" else 12 * (s.octave + (LOGIC_BASS_OCTAVE if slot == "bass" else 0))
            return "logic", LOGIC_CHANNEL[slot], max(0, min(127, pitch + shift))
        if slot == "drums":
            if s.program != BRUSH:               # sticks: no swirl, and the right hand is on the snare
                if pitch in SWIRL_KEYS:
                    return None
                pitch = 38 if pitch == RIGHT else pitch
            return "synth", SYNTH_CHANNEL[slot], LOGIC_TO_GM.get(pitch, pitch)
        return "synth", SYNTH_CHANNEL[slot], pitch if slot == "perc" else max(0, min(127, pitch + 12 * s.octave))

    def _let_go(self, slot: str) -> None:
        for key in [k for k in self._held if k[0] == slot]:
            self.off(*key)

    def close(self) -> None:
        """Silence everything, but keep the port and the synth for the next tune."""
        for key in list(self._held):
            self.off(*key)

    def shut_down(self) -> None:
        self.close()
        if self._router is not None:
            for ch in LOGIC_CHANNEL.values():
                self._router.all_notes_off(channel=ch)
            time.sleep(0.05)                     # let the last note-offs out before the port goes
            self._router.close()
            self._router = None
        if self._synth is not None:
            self._synth.delete()
            self._synth = None

    def clock_callbacks(self) -> dict:
        out: dict[str, Callable] = {"on_part_on": self.on, "on_part_off": self.off}
        for name, slot in (("piano", "piano"), ("bass", "bass"), ("drum", "drums")):
            out[f"on_{name}_on"] = lambda p, v, k=slot: self.on(k, p, v)
            out[f"on_{name}_off"] = lambda p, k=slot: self.off(k, p)
        return out


__all__ = ["Mixer", "SLOTS", "Strip", "logic_is_running", "strips_for"]
