"""Where the live band's notes go: Logic through a virtual MIDI port, or FluidSynth.

MIDI channels (1-based, as Logic shows them): piano 1, bass 2, drums 10,
brush swirl 11 (it is a separate instrument in Logic).
"""
from __future__ import annotations

import time

import mido

from ..midi.output_router import MidiOutputRouter
from .fluidsynth_player import BASS_CHANNEL, DRUM_CHANNEL, PIANO_CHANNEL, FluidSynthPlayer
from .soundfont_loader import soundfont_path

PORT_NAME = "Live Band"              # must not contain "nord", see MidiOutputRouter.open_virtual
MIDI_CHANNEL = {"piano": 0, "bass": 1, "drums": 9, "swirl": 10}
SWIRL_KEYS = range(108, 112)
FLUID_CHANNEL = {"piano": PIANO_CHANNEL, "bass": BASS_CHANNEL, "drums": DRUM_CHANNEL}
GM_BRUSH_KIT = 40
# The bass regions in the Trio projects are transposed up an octave to suit
# Logic's Upright Bass. Live notes get no region transpose, so it is added here.
LOGIC_BASS_OCTAVE = 1
# Logic's brush kit has keys General MIDI does not: right brush and foot hi-hat.
LOGIC_TO_GM = {86: 39, 33: 44, 59: 51, **{k: 40 for k in SWIRL_KEYS}}


def band_is_playing() -> bool:
    """Is another live band already sending? Two at once double every note."""
    try:
        return any(PORT_NAME.lower() in n.lower() for n in mido.get_input_names())
    except Exception:  # noqa: BLE001
        return False


def logic_is_running() -> bool:
    """Logic publishes MIDI ports of its own while it is open."""
    try:
        return any("logic pro" in n.lower() for n in mido.get_output_names())
    except Exception:  # noqa: BLE001 - no MIDI system at all
        return False


class BandOutput:
    """Call :meth:`open`, hand :meth:`on` / :meth:`off` to the clock, then :meth:`close`."""

    def __init__(self, bass_octave: int | None = None) -> None:
        """``bass_octave`` shifts the bass; None means what suits the sound opened."""
        self._bass_octave = bass_octave
        self.router: MidiOutputRouter | None = None
        self.fluid: FluidSynthPlayer | None = None
        self._sounding: set[tuple[str, int]] = set()
        self._gm_held: dict[tuple[int, int], int] = {}     # several of our keys can share one GM key

    def open(self, sound: str = "auto", port_name: str = PORT_NAME) -> str:
        """Open ``"logic"`` or ``"builtin"`` sound; ``"auto"`` picks Logic when it
        is running. Returns what was opened; raises RuntimeError if nothing was."""
        if sound == "logic" or (sound == "auto" and logic_is_running()):
            router = MidiOutputRouter()
            if router.open_virtual(port_name):
                self.router = router
                return "logic"
            if sound == "logic":
                raise RuntimeError("could not create the virtual MIDI port")
        font = soundfont_path()
        fluid = FluidSynthPlayer()
        if font is None or not fluid.start(font):
            raise RuntimeError("built-in sound is not available (FluidSynth or its soundfont is missing)")
        fluid.program_select(DRUM_CHANNEL, GM_BRUSH_KIT, bank=128)
        self.fluid = fluid
        return "builtin"

    def _shift(self, kind: str, pitch: int) -> int:
        if kind != "bass":
            return pitch
        octave = self._bass_octave
        if octave is None:
            octave = LOGIC_BASS_OCTAVE if self.router is not None else 0
        return max(0, min(127, pitch + 12 * octave))

    def on(self, kind: str, pitch: int, velocity: int) -> None:
        self._sounding.add((kind, pitch))
        pitch = self._shift(kind, pitch)
        if self.router is not None:
            self.router.note_on(pitch, velocity, channel=self._channel(kind, pitch))
        elif self.fluid is not None:
            key = (FLUID_CHANNEL[kind], self._gm(kind, pitch))
            self._gm_held[key] = self._gm_held.get(key, 0) + 1
            self.fluid.noteon(*key, velocity)

    def off(self, kind: str, pitch: int) -> None:
        self._sounding.discard((kind, pitch))
        pitch = self._shift(kind, pitch)
        if self.router is not None:
            self.router.note_off(pitch, channel=self._channel(kind, pitch))
        elif self.fluid is not None:
            key = (FLUID_CHANNEL[kind], self._gm(kind, pitch))
            left = self._gm_held.get(key, 1) - 1
            if left > 0:
                self._gm_held[key] = left
            else:
                self._gm_held.pop(key, None)
                self.fluid.noteoff(*key)

    def close(self) -> None:
        for kind, pitch in list(self._sounding):
            self.off(kind, pitch)
        if self.router is not None:
            for ch in MIDI_CHANNEL.values():
                self.router.all_notes_off(channel=ch)
            time.sleep(0.05)             # let the last note-offs out before the port goes
            self.router.close()
            self.router = None
        if self.fluid is not None:
            self.fluid.all_notes_off()
            self.fluid.stop()
            self.fluid = None

    def clock_callbacks(self) -> dict:
        """The six note callbacks :class:`MasterClock` asks for."""
        out = {}
        for name, kind in (("piano", "piano"), ("bass", "bass"), ("drum", "drums")):
            out[f"on_{name}_on"] = lambda p, v, k=kind: self.on(k, p, v)
            out[f"on_{name}_off"] = lambda p, k=kind: self.off(k, p)
        return out

    @staticmethod
    def _channel(kind: str, pitch: int) -> int:
        return MIDI_CHANNEL["swirl" if kind == "drums" and pitch in SWIRL_KEYS else kind]

    @staticmethod
    def _gm(kind: str, pitch: int) -> int:
        return LOGIC_TO_GM.get(pitch, pitch) if kind == "drums" else pitch
