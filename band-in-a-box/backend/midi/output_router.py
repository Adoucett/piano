"""MIDI output: route to the Nord (primary) and optionally a FluidSynth fallback."""
from __future__ import annotations

from typing import Optional

import mido


class MidiOutputRouter:
    """
    Sends MIDI messages to the configured output port. Falls back to FluidSynth
    if no port is available and a FluidSynth engine has been supplied.
    """

    def __init__(self) -> None:
        self._port_name: str | None = None
        self._port: Optional[mido.ports.BaseOutput] = None
        self._fluid = None
        self._all_notes_off_pending = False
        self._transpose = 0  # semitones added to outgoing notes

    def set_port(self, port_name: str | None) -> None:
        if self._port is not None:
            try:
                self._port.close()
            except Exception:
                pass
        self._port = None
        self._port_name = port_name
        if port_name is None:
            return
        try:
            self._port = mido.open_output(port_name)
        except Exception:
            self._port = None

    def open_virtual(self, port_name: str) -> bool:
        """Create a MIDI port of our own that other apps (Logic) can listen to.

        Don't put "nord" in the name: :func:`ports.find_nord_input` would take
        it for the piano.
        """
        self.set_port(None)
        try:
            self._port = mido.open_output(port_name, virtual=True)
        except Exception:
            return False
        self._port_name = port_name
        return True

    def set_fluidsynth(self, engine) -> None:  # FluidSynthEngine | None
        self._fluid = engine

    def set_transpose(self, semitones: int) -> None:
        """Semitones added to every outgoing pitch. Use this to compensate when
        the target instrument (Nord) has its own transpose engaged - sending
        `internal_pitch + transpose` makes the audio match the player's
        intended key."""
        self._transpose = int(semitones)

    @property
    def has_target(self) -> bool:
        return self._port is not None or self._fluid is not None

    def port_name(self) -> str | None:
        return self._port_name

    def note_on(self, pitch: int, velocity: int, channel: int = 0) -> None:
        velocity = max(1, min(127, int(velocity)))
        p = max(0, min(127, int(pitch) + self._transpose))
        if self._port is not None:
            try:
                self._port.send(mido.Message("note_on", note=p, velocity=velocity, channel=channel))
            except Exception:
                pass
        if self._fluid is not None:
            try:
                self._fluid.note_on(channel, p, velocity)
            except Exception:
                pass

    def note_off(self, pitch: int, channel: int = 0) -> None:
        p = max(0, min(127, int(pitch) + self._transpose))
        if self._port is not None:
            try:
                self._port.send(mido.Message("note_off", note=p, velocity=0, channel=channel))
            except Exception:
                pass
        if self._fluid is not None:
            try:
                self._fluid.note_off(channel, p)
            except Exception:
                pass

    def all_notes_off(self, channel: int = 0) -> None:
        if self._port is not None:
            try:
                self._port.send(mido.Message("control_change", control=123, value=0, channel=channel))
            except Exception:
                pass
        if self._fluid is not None:
            try:
                for p in range(0, 128):
                    self._fluid.note_off(channel, p)
            except Exception:
                pass

    def sustain(self, pressed: bool, channel: int = 0) -> None:
        """Send sustain pedal (CC 64). value >= 64 = pressed, < 64 = released."""
        value = 127 if pressed else 0
        if self._port is not None:
            try:
                self._port.send(mido.Message("control_change", control=64, value=value, channel=channel))
            except Exception:
                pass
        if self._fluid is not None:
            try:
                self._fluid.cc(channel, 64, value)
            except Exception:
                pass

    def control_change(self, controller: int, value: int, channel: int = 0) -> None:
        """Generic CC sender - exposed for future extension (soft pedal CC 67, etc.)."""
        if self._port is not None:
            try:
                self._port.send(mido.Message("control_change", control=controller, value=value, channel=channel))
            except Exception:
                pass
        if self._fluid is not None:
            try:
                self._fluid.cc(channel, controller, value)
            except Exception:
                pass

    def close(self) -> None:
        if self._port is not None:
            try:
                self.sustain(False)
                self.all_notes_off()
                self._port.close()
            except Exception:
                pass
            self._port = None
