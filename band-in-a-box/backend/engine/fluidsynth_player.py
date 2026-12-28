"""Thin wrapper around pyFluidSynth for the bass + drums backing band.

Channel allocation:

================  ============================================================
Channel           Purpose
================  ============================================================
0                 Piano (only used as fallback if the Nord MIDI out is absent;
                  otherwise piano comping routes through ``output_router``).
9                 GM drum kit (standard).
32                Acoustic bass (GM program 32).
================  ============================================================

The class is **defensive**: if pyFluidSynth or the native ``libfluidsynth``
library isn't available, ``FluidSynthPlayer.start()`` returns ``False`` and
all subsequent ``noteon``/``noteoff``/``cc``/``program_select`` calls become
no-ops. Tests and headless smoke runs work without an audio device that way.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional


log = logging.getLogger("nordlm.backend.engine.fluidsynth")


# ---------------------------------------------------------------------------
# Channel constants
# ---------------------------------------------------------------------------

PIANO_CHANNEL = 0
DRUM_CHANNEL = 9
BASS_CHANNEL = 32

GM_PROG_ACOUSTIC_BASS = 32       # GM patch number (0-indexed)
GM_PROG_ACOUSTIC_PIANO = 0


# ---------------------------------------------------------------------------
# Player
# ---------------------------------------------------------------------------

class FluidSynthPlayer:
    """Lifecycle:

        player = FluidSynthPlayer()
        ok = player.start(soundfont_path)            # returns False if disabled
        ...
        player.noteon(BASS_CHANNEL, 36, 90)
        player.noteoff(BASS_CHANNEL, 36)
        ...
        player.stop()
    """

    def __init__(
        self,
        sample_rate: int = 44_100,
        gain: float = 0.6,
        driver: str = "coreaudio",
    ) -> None:
        self._sample_rate = sample_rate
        self._gain = gain
        self._driver = driver
        self._synth: Any = None  # fluidsynth.Synth instance once started
        self._sfid: int | None = None
        self._soundfont_path: Path | None = None
        self._started = False
        self._driver_started = False

    # ----- lifecycle -------------------------------------------------------

    def start(self, soundfont_path: Path | str) -> bool:
        """Open FluidSynth, load the soundfont, program-select the GM patches.

        Returns ``True`` on success. On failure (missing native lib, missing
        SF2, audio driver refused) returns ``False`` and leaves the player in
        a safe no-op state so the rest of the app keeps working.
        """
        if self._started:
            return True

        try:
            import fluidsynth  # type: ignore[import-not-found]
        except Exception as exc:  # noqa: BLE001
            log.warning("FluidSynth Python binding unavailable: %s", exc)
            return False

        sf_path = Path(soundfont_path)
        if not sf_path.exists():
            log.warning("FluidSynth: soundfont not found at %s", sf_path)
            return False

        try:
            synth = fluidsynth.Synth(samplerate=float(self._sample_rate), gain=self._gain)
        except Exception as exc:  # noqa: BLE001
            log.warning("FluidSynth: Synth() construction failed: %s", exc)
            return False

        try:
            synth.start(driver=self._driver)
            self._driver_started = True
        except Exception as exc:  # noqa: BLE001
            log.warning(
                "FluidSynth: audio driver %r refused (%s); continuing in "
                "silent mode (events will dispatch but produce no sound).",
                self._driver, exc,
            )
            self._driver_started = False

        try:
            sfid = synth.sfload(str(sf_path))
        except Exception as exc:  # noqa: BLE001
            log.warning("FluidSynth: sfload(%s) failed: %s", sf_path, exc)
            try:
                synth.delete()
            except Exception:
                pass
            return False

        self._synth = synth
        self._sfid = sfid
        self._soundfont_path = sf_path
        self._started = True

        # Default program selects: piano on ch 0, drums on ch 9, bass on ch 32
        self.program_select(PIANO_CHANNEL, GM_PROG_ACOUSTIC_PIANO, bank=0)
        self.program_select(BASS_CHANNEL, GM_PROG_ACOUSTIC_BASS, bank=0)
        # GM drums live on bank 128 in most banks (incl. GeneralUser GS)
        self.program_select(DRUM_CHANNEL, 0, bank=128)

        log.info(
            "FluidSynth started (sf=%s, driver=%s, audio=%s)",
            sf_path.name, self._driver,
            "live" if self._driver_started else "silent",
        )
        return True

    def stop(self) -> None:
        if not self._started or self._synth is None:
            return
        synth = self._synth
        try:
            for ch in (PIANO_CHANNEL, DRUM_CHANNEL, BASS_CHANNEL):
                try:
                    synth.cc(ch, 123, 0)  # all-notes-off
                except Exception:
                    pass
            synth.delete()
        except Exception as exc:  # noqa: BLE001
            log.debug("FluidSynth: shutdown raised %s (ignored)", exc)
        finally:
            self._synth = None
            self._sfid = None
            self._started = False
            self._driver_started = False

    # ----- queries ---------------------------------------------------------

    @property
    def started(self) -> bool:
        return self._started

    @property
    def soundfont(self) -> Optional[Path]:
        return self._soundfont_path

    # ----- MIDI ops --------------------------------------------------------

    def noteon(self, channel: int, pitch: int, velocity: int) -> None:
        if not self._started or self._synth is None:
            return
        try:
            self._synth.noteon(int(channel), int(pitch) & 0x7F, int(velocity) & 0x7F)
        except Exception as exc:  # noqa: BLE001
            log.debug("noteon ch=%d p=%d failed: %s", channel, pitch, exc)

    def noteoff(self, channel: int, pitch: int) -> None:
        if not self._started or self._synth is None:
            return
        try:
            self._synth.noteoff(int(channel), int(pitch) & 0x7F)
        except Exception as exc:  # noqa: BLE001
            log.debug("noteoff ch=%d p=%d failed: %s", channel, pitch, exc)

    def cc(self, channel: int, controller: int, value: int) -> None:
        if not self._started or self._synth is None:
            return
        try:
            self._synth.cc(int(channel), int(controller) & 0x7F, int(value) & 0x7F)
        except Exception as exc:  # noqa: BLE001
            log.debug("cc ch=%d ctrl=%d failed: %s", channel, controller, exc)

    def program_select(self, channel: int, program: int, bank: int = 0) -> None:
        if not self._started or self._synth is None or self._sfid is None:
            return
        try:
            self._synth.program_select(int(channel), self._sfid, int(bank), int(program))
        except Exception as exc:  # noqa: BLE001
            log.debug(
                "program_select ch=%d bank=%d prog=%d failed: %s",
                channel, bank, program, exc,
            )

    def all_notes_off(self) -> None:
        for ch in (PIANO_CHANNEL, DRUM_CHANNEL, BASS_CHANNEL):
            self.cc(ch, 123, 0)
