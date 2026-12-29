"""The mixer: every instrument of the band, each to Logic or to the built-in sounds.

It has the same ``on`` / ``off`` / ``close`` / ``clock_callbacks`` as
:class:`~backend.engine.band_output.BandOutput`, so ``live_band.play`` can use
either. This one stays open between tunes: ``close`` only silences it.

Who plays on which port and channel in Logic is in :mod:`.rig`.
"""
from __future__ import annotations

import asyncio
import logging
import subprocess
import time
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from ..engine.band_output import (LOGIC_TO_GM, SWIRL_KEYS, band_is_playing,
                                  logic_is_running)
from ..engine.balance import BALANCE
from ..engine.drummer import RIGHT
from ..engine.genres import BRUSH, Genre
from ..engine.soundfont_loader import soundfont_path
from .rig import CHECK, FIRST, PORTS, RIG, Ports, player_of

log = logging.getLogger(__name__)

SLOTS = ("bass", "drums", "keys", "keys2", "guitar", "pad", "lead", "perc")
LOGIC_HAS = ("bass", "drums")      # what "Live Band.logicx" has a track for; the page can add to this
LOGIC_CHANNEL = {"piano": 0, "bass": 1, "keys": 2, "guitar": 3, "pad": 4, "lead": 5, "keys2": 6, "perc": 7, "drums": 9, "swirl": 10}
SYNTH_CHANNEL = {"piano": 0, "bass": 1, "keys": 2, "guitar": 3, "pad": 4, "lead": 5, "keys2": 6, "perc": 7, "drums": 9}
EXPRESSION = 11                  # turns an instrument in Logic down without moving its fader
BY_EXPRESSION = ("drums", "swirl")       # the instruments in Logic that listen to it; the bass there does not
FULL = 0.85                      # the master fader here means: as Logic is mixed
GAIN = 0.55                      # for a style nobody has measured


def logic_cpu() -> float:
    """How hard Logic is working, in percent of one processor. 0 if that cannot be told."""
    try:
        text = subprocess.run(["ps", "-Aceo", "%cpu=,comm="], capture_output=True, text=True, timeout=3, check=False).stdout
        return sum(float(line.split()[0].replace(",", ".")) for line in text.splitlines() if line.strip().endswith("Logic Pro"))
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0.0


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


def strips_for(genre: Genre, logic: bool, rig: Iterable[str] = FIRST) -> list[Strip]:
    """The mixer as a genre wants it. Whoever has a track of his own in Logic plays there. With
    only the first four tracks that is bass and drums, where the sounds loaded there suit the style."""
    out = "logic" if logic and genre.logic else "synth"
    parts = [Strip("bass", "Bass", genre.bass_sound, out=out), Strip("drums", "Drums", genre.kit, out=out),
             *(Strip(p.slot, p.name, p.program, p.on, pan=p.pan) for p in genre.parts)]
    for s in parts:                              # Logic has a balance of its own
        if logic and frozenset(rig) > FIRST:
            s.out = "logic" if player_of(s.slot, s.program, rig) in rig else "synth"
        s.volume = usual_volume(genre, s.slot, s.out)
    return parts


def usual_volume(genre: Genre, slot: str, out: str) -> int:
    """Where a fader stands until somebody moves it."""
    return int(BALANCE.get(genre.id, {}).get(slot, 90)) if out == "synth" else 100


class Mixer:
    def __init__(self, on_note: Callable[[str, int], None] | None = None) -> None:
        self.strips: dict[str, Strip] = {}
        self.on_note = on_note                   # told (slot, velocity) of every note that sounds
        self.on_sent: Callable[..., None] | None = None      # told ("on" | "off" | "muted", slot, pitch, velocity, where)
        self._shut = False                       # after a panic nothing sounds until the next tune
        self.logic_piano = True
        self.silent = False                      # for tests: do everything but make sound
        self._router: Ports | None = None
        self.rig: frozenset[str] = FIRST         # who has a track in Logic
        self._synth: Any = None
        self._font = 0
        self._gain, self._level = GAIN, 1.0
        self._held: dict[tuple[str, int], tuple[str, int, int]] = {}
        self._count: dict[tuple[str, int, int], int] = {}    # several of our keys can share one

    # ----- opening ----------------------------------------------------------------

    def open(self) -> str | None:
        """Open whatever the strips need. Returns a problem to show, or None."""
        problem = self.prepare({s.out for s in self.strips.values()})
        if problem is None:
            for s in self.strips.values():
                self._program(s)
        return problem

    def prepare(self, outs: set[str]) -> str | None:
        """Open these outputs if they are not. Loading the sounds takes a while, so
        while the band plays this belongs in another thread."""
        if self.silent:
            return None
        if "logic" in outs and self._router is None:
            if band_is_playing():
                return "Another live band is already playing in a terminal. Stop that one first (Ctrl-C there)."
            router = Ports()
            if not router.open(self._ports_needed()):
                return "Could not create the MIDI port for Logic."
            self._router = router
            self._level_in_logic()
        if "synth" in outs and self._synth is None and not self._open_synth():
            return "The built-in sounds are not available (FluidSynth or its sound file is missing)."
        return None

    def _ports_needed(self) -> int:
        return 1 + max(RIG[who].channel for who in self.rig) // 16

    def _channels(self) -> set[int]:
        """Everywhere in Logic a note of ours can be, tracks he made himself included."""
        return {*LOGIC_CHANNEL.values(), *(RIG[who].channel for who in self.rig)}

    def set_rig(self, who: Iterable[str]) -> str | None:
        """Logic has a track for each of these. A problem, or None."""
        self.close()
        self.rig = frozenset(who) & RIG.keys() | FIRST
        if self._router is not None and not self._router.open(self._ports_needed()):
            return "Could not create another MIDI port for Logic."
        return None

    async def sound_check(self, who: str, seconds: float = 6.0) -> str | None:
        """One instrument in Logic by itself, for a few seconds. Without a name only the ports are opened."""
        problem = await asyncio.to_thread(self.prepare, {"logic"})
        if problem is None and self._router is not None and not self._router.open(len(PORTS)):
            problem = "Could not create another MIDI port for Logic."
        if problem or who not in RIG or self._router is None:
            return problem
        player, keys = RIG[who], CHECK.get(who, (60, 64, 67))
        for n in range(round(seconds / 0.5)):
            key = keys[n % len(keys)] + 12 * player.octave
            self._router.note_on(key, 85, channel=player.channel)
            try:
                await asyncio.sleep(0.45)
            finally:
                self._router.note_off(key, channel=player.channel)
            await asyncio.sleep(0.05)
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
        """How loud everybody is: the style's own gain, times the master fader."""
        self._gain, self._level = BALANCE.get(genre.id, {}).get("gain", GAIN), level
        self._level_in_logic()
        if self._synth is not None:
            self._synth.setting("synth.gain", self._gain * self._level)

    def _level_in_logic(self) -> None:
        """Logic's faders are his. The master turns the instruments down instead: the drums
        by expression, the others by how hard they are played."""
        if self._router is not None:
            for name in BY_EXPRESSION:
                self._router.control_change(EXPRESSION, round(127 * min(1.0, self._level / FULL)), channel=LOGIC_CHANNEL[name])

    def remind_logic(self) -> None:
        """Logic forgets what was turned down when it opens a project, or a keyboard is plugged in."""
        if self._router is not None:
            if not self.logic_piano:
                self.set_logic_piano(False)
            if self._level < FULL:
                self._level_in_logic()

    def update(self, slot: str, **change: Any) -> str | None:
        s = self.strips.get(slot)
        if s is None:
            return None
        for k, v in change.items():
            if k in Strip.__dataclass_fields__ and k != "slot":
                setattr(s, k, type(getattr(s, k))(v))
        for other in {k[0] for k in self._held}:     # one solo silences all the others
            if not self.audible(other) or other == slot and "out" in change:
                self._let_go(other)
        problem = self.open() if "out" in change and (self._synth or self._router) else None
        self._program(s)
        return problem

    def set_logic_piano(self, on: bool) -> str | None:
        """Logic's own piano, which the Nord plays directly: heard or not. A problem, or None."""
        if on and self._router is None:
            return None                          # it was never turned down
        problem = self.prepare({"logic"})
        if problem is None and self._router is not None:
            self._router.control_change(EXPRESSION, 127 if on else 0, channel=LOGIC_CHANNEL["piano"])
            self.logic_piano = on
        return problem

    def audible(self, slot: str) -> bool:
        s = self.strips.get(slot)
        if s is None:
            return slot == "piano"
        return s.on and (s.solo or not any(x.solo for x in self.strips.values()))

    def present(self, slot: str) -> bool:
        """Is this player on the stand? The others play differently when it is not.
        Solo does not count: that is for listening closely, not for sending people home."""
        s = self.strips.get(slot)
        return s is None or s.on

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
        if self._shut or not self.audible(slot):
            if self.on_sent is not None:
                self.on_sent("muted", slot, pitch, velocity, None)
            return
        s = self.strips.get(slot) or Strip(slot)
        where = self._where(s, pitch)
        if where is None:
            if self.on_sent is not None:
                self.on_sent("muted", slot, pitch, velocity, None)
            return
        self.off(slot, pitch)
        self._held[slot, pitch] = where
        self._count[where] = self._count.get(where, 0) + 1
        out, ch, key = where
        if out == "logic":                       # a volume message would move Logic's own fader
            level = 1.0 if slot in BY_EXPRESSION else min(1.0, self._level / FULL)
            velocity = max(1, min(127, round(velocity * level * s.volume / 100)))
            if self._router is not None and level > 0.02:
                self._router.note_on(key, velocity, channel=ch)
        elif self._synth is not None:
            self._synth.noteon(ch, key, velocity)
        if self.on_sent is not None:
            self.on_sent("on", slot, pitch, velocity, where)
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
        if self.on_sent is not None:
            self.on_sent("off", slot, pitch, 0, where)
        if out == "logic" and self._router is not None:
            self._router.note_off(key, channel=ch)
        elif out == "synth" and self._synth is not None:
            self._synth.noteoff(ch, key)

    def _where(self, s: Strip, pitch: int) -> tuple[str, int, int] | None:
        """(output, channel, key) for one of our notes; None if this kit has no such sound."""
        slot = s.slot
        if s.out == "logic":
            who = player_of(slot, s.program, self.rig)
            if who == "brushes":
                return "logic", LOGIC_CHANNEL["swirl" if pitch in SWIRL_KEYS else "drums"], pitch
            if slot == "drums":
                pitch = 38 if pitch == RIGHT else pitch
                return None if pitch in SWIRL_KEYS else ("logic", RIG[who].channel, LOGIC_TO_GM.get(pitch, pitch))
            channel = RIG[who].channel if who in self.rig else LOGIC_CHANNEL[slot]      # a track he made himself
            shift = 0 if slot == "perc" else 12 * (s.octave + RIG[who].octave)
            return "logic", channel, max(0, min(127, pitch + shift))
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

    def panic(self) -> None:
        """Quiet, now, and it stays quiet until :meth:`reopen`. The channel the
        player's own piano may use is left alone."""
        self._shut = True
        self.close()
        for ch in self._channels() - {LOGIC_CHANNEL["piano"]}:
            if self._router is not None:
                self._router.all_notes_off(channel=ch)
                self._router.control_change(120, 0, channel=ch)      # all sound off: tails too
        if self._synth is not None:
            for ch in SYNTH_CHANNEL.values():
                self._synth.cc(ch, 123, 0)
                self._synth.cc(ch, 120, 0)

    def reopen(self) -> None:
        self._shut = False

    def shut_down(self) -> None:
        self.close()
        if self._router is not None:
            if not self.logic_piano:             # do not leave it silent without us
                self.set_logic_piano(True)
            self._level = FULL                   # nor the drums turned down
            self._level_in_logic()
            for ch in self._channels():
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


__all__ = ["LOGIC_CHANNEL", "LOGIC_HAS", "Mixer", "SLOTS", "Strip", "logic_cpu", "logic_is_running", "strips_for", "usual_volume"]
