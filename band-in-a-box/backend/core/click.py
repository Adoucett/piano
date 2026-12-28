"""Audible metronome click - persistent low-latency audio stream.

Architecture: open a single `sd.OutputStream` once at construction. It runs
its callback in the OS audio-driver thread (NOT the GUI thread). When the
metronome fires, `play()` simply atomic-swaps a pointer to a pre-rendered
buffer; the audio callback consumes it on its next tick (~3-6 ms later).

The GUI thread never blocks on audio I/O, so the piano roll and other widgets
keep painting smoothly even when the click is going.

Sound presets - each one is a clean tone with a smooth envelope; no noise
bursts (which is what made the previous version painful to listen to).

    "Beep"       - classic Korg/Boss metronome sine beep
    "Click"      - wooden click stick, two damped sines
    "Clave"      - FM-synthesized clave
    "Cowbell"    - detuned dual-sine metallic
    "Soft tick"  - very gentle subliminal tick
"""
from __future__ import annotations

import threading
from typing import Optional

import numpy as np


SAMPLE_RATE = 44100

SOUND_TYPES: list[str] = ["Beep", "Click", "Clave", "Cowbell", "Soft tick"]


class AudioClick:
    """Persistent low-latency click generator."""

    def __init__(
        self,
        sound_type: str = "Beep",
        volume: float = 0.4,
        blocksize: int = 256,
    ) -> None:
        self._sd = None
        try:
            import sounddevice as sd  # type: ignore
            self._sd = sd
        except Exception:
            self._sd = None

        self._sound_type = sound_type if sound_type in SOUND_TYPES else "Beep"
        self._volume = max(0.0, min(1.0, float(volume)))
        self._blocksize = int(blocksize)

        # Pre-render each sound at unit volume; we'll scale by `_volume` at
        # play-time so the user can adjust on the fly without rebuilding.
        self._buffers: dict[str, dict[str, np.ndarray]] = _build_sound_library()
        self._buzzer: np.ndarray | None = _synth_buzz()
        self._reward: np.ndarray | None = _synth_reward()

        # Audio callback state
        self._lock = threading.Lock()
        self._pending: Optional[np.ndarray] = None
        self._pending_pos = 0

        self._stream = None
        if self._sd is not None:
            try:
                self._stream = self._sd.OutputStream(
                    samplerate=SAMPLE_RATE,
                    channels=1,
                    blocksize=self._blocksize,
                    callback=self._audio_callback,
                    latency="low",
                    dtype="float32",
                )
                self._stream.start()
            except Exception:
                self._stream = None

    @property
    def available(self) -> bool:
        return self._stream is not None

    def set_sound_type(self, name: str) -> None:
        if name in SOUND_TYPES:
            self._sound_type = name

    def set_volume(self, vol: float) -> None:
        self._volume = max(0.0, min(1.0, float(vol)))

    def play(self, downbeat: bool) -> None:
        """Queue a click. Called from the GUI thread; non-blocking, lock-free
        from the GUI's perspective (the lock is taken for nanoseconds)."""
        if not self.available:
            return
        bufs = self._buffers.get(self._sound_type)
        if bufs is None:
            return
        # Pre-scale by current volume so the callback does no math.
        buf = bufs["downbeat" if downbeat else "offbeat"] * self._volume
        with self._lock:
            self._pending = buf
            self._pending_pos = 0

    def buzz(self, volume_mult: float = 1.0) -> None:
        """Play a brief low-pitched dissonant buzz for wrong-note feedback.
        Independent of the main click volume so the buzzer can be louder/
        softer relative to the metronome ticks."""
        if not self.available or self._buzzer is None:
            return
        buf = self._buzzer * self._volume * float(volume_mult)
        with self._lock:
            self._pending = buf
            self._pending_pos = 0

    def reward(self) -> None:
        """Play a soft pleasant chime - for positive reinforcement on a correct
        target hit (used by Lesson Mode)."""
        if not self.available or self._reward is None:
            return
        buf = self._reward * self._volume
        with self._lock:
            self._pending = buf
            self._pending_pos = 0

    def close(self) -> None:
        """Stop the audio stream cleanly on app shutdown."""
        if self._stream is None:
            return
        try:
            self._stream.stop()
            self._stream.close()
        except Exception:
            pass
        self._stream = None

    # ------------------------------------------------------------------
    # Audio driver thread callback
    # ------------------------------------------------------------------

    def _audio_callback(self, outdata, frames, time, status) -> None:
        # Runs on the OS audio thread, NOT the GUI thread.
        with self._lock:
            pending = self._pending
            pos = self._pending_pos
            if pending is None:
                outdata.fill(0.0)
                return
            remaining = len(pending) - pos
            n = min(remaining, frames)
            outdata[:n, 0] = pending[pos:pos + n]
            if n < frames:
                outdata[n:, 0] = 0.0
            self._pending_pos = pos + n
            if self._pending_pos >= len(pending):
                self._pending = None
                self._pending_pos = 0


# ----------------------------------------------------------------------
# Sound synthesis (offline, runs once at construction)
# ----------------------------------------------------------------------


def _build_sound_library() -> dict[str, dict[str, np.ndarray]]:
    """Render every preset's downbeat and offbeat sample at unit gain."""
    return {
        "Beep": {
            "downbeat": _synth_beep(880.0, 50, 0.55),
            "offbeat":  _synth_beep(660.0, 40, 0.40),
        },
        "Click": {
            "downbeat": _synth_click(1200.0, 35, 0.55),
            "offbeat":  _synth_click(900.0, 30, 0.38),
        },
        "Clave": {
            "downbeat": _synth_clave(1800.0, 30, 0.50),
            "offbeat":  _synth_clave(1300.0, 25, 0.35),
        },
        "Cowbell": {
            "downbeat": _synth_cowbell(560.0, 90, 0.45),
            "offbeat":  _synth_cowbell(470.0, 70, 0.32),
        },
        "Soft tick": {
            "downbeat": _synth_softtick(2400.0, 18, 0.35),
            "offbeat":  _synth_softtick(1800.0, 14, 0.22),
        },
    }


def _t_array(dur_ms: float) -> tuple[np.ndarray, int]:
    n = int(SAMPLE_RATE * dur_ms / 1000.0)
    t = np.linspace(0.0, dur_ms / 1000.0, n, endpoint=False, dtype=np.float32)
    return t, n


def _envelope_smooth(n: int, attack_ms: float, release_ms: float) -> np.ndarray:
    """Linear attack, squared cosine release. Eliminates harsh clicks at the
    edges that would otherwise add unintended high-frequency content."""
    attack = max(1, int(SAMPLE_RATE * attack_ms / 1000.0))
    release = max(1, int(SAMPLE_RATE * release_ms / 1000.0))
    env = np.ones(n, dtype=np.float32)
    a = min(attack, n)
    env[:a] = np.linspace(0.0, 1.0, a, dtype=np.float32)
    r_start = max(0, n - release)
    r_len = n - r_start
    if r_len > 0:
        # Cosine release: smoother than linear
        env[r_start:] = 0.5 * (1 + np.cos(np.linspace(0.0, np.pi, r_len, dtype=np.float32)))
    return env


def _synth_beep(freq: float, dur_ms: float, gain: float) -> np.ndarray:
    """Clean sine wave with smooth envelope - classic Korg/Boss style."""
    t, n = _t_array(dur_ms)
    env = _envelope_smooth(n, attack_ms=4, release_ms=dur_ms - 4)
    sig = np.sin(2 * np.pi * freq * t) * env * gain
    return sig.astype(np.float32)


def _synth_click(freq: float, dur_ms: float, gain: float) -> np.ndarray:
    """Wood-block-ish: damped sine fundamental + soft octave. Decays quickly
    but smoothly; no transient burst, so it never feels piercing."""
    t, n = _t_array(dur_ms)
    decay = np.exp(-t * 70.0).astype(np.float32)
    fade = _envelope_smooth(n, attack_ms=2, release_ms=8)
    sig = (
        np.sin(2 * np.pi * freq * t)
        + 0.35 * np.sin(2 * np.pi * freq * 2.0 * t)
    ) * decay * fade * gain
    return sig.astype(np.float32)


def _synth_clave(freq: float, dur_ms: float, gain: float) -> np.ndarray:
    """FM synthesis - sharper wooden character, like Latin clave sticks."""
    t, n = _t_array(dur_ms)
    decay = np.exp(-t * 90.0).astype(np.float32)
    fade = _envelope_smooth(n, attack_ms=1, release_ms=5)
    mod = np.sin(2 * np.pi * freq * 1.5 * t) * decay * 2.0
    sig = np.sin(2 * np.pi * freq * t + mod) * decay * fade * gain
    return sig.astype(np.float32)


def _synth_cowbell(freq: float, dur_ms: float, gain: float) -> np.ndarray:
    """Two slightly-detuned sines - metallic but not painful."""
    t, n = _t_array(dur_ms)
    decay = np.exp(-t * 22.0).astype(np.float32)
    fade = _envelope_smooth(n, attack_ms=3, release_ms=20)
    f2 = freq * 1.5
    sig = (
        0.55 * np.sin(2 * np.pi * freq * t)
        + 0.45 * np.sin(2 * np.pi * f2 * t)
    ) * decay * fade * gain
    return sig.astype(np.float32)


def _synth_softtick(freq: float, dur_ms: float, gain: float) -> np.ndarray:
    """Very gentle, almost subliminal tick - for long practice sessions."""
    t, n = _t_array(dur_ms)
    decay = np.exp(-t * 180.0).astype(np.float32)
    fade = _envelope_smooth(n, attack_ms=1, release_ms=4)
    sig = np.sin(2 * np.pi * freq * t) * decay * fade * gain
    return sig.astype(np.float32)


def _synth_buzz() -> np.ndarray:
    """Wrong-note buzzer: low minor-second dyad with mild grit, ~220ms.
    Distinct enough to register as 'wrong' but tuned to be unpleasant
    rather than painful (no harsh high frequencies)."""
    t, n = _t_array(220)
    decay = np.exp(-t * 6.0).astype(np.float32)
    fade = _envelope_smooth(n, attack_ms=8, release_ms=120)
    # Low minor 2nd (A1 + A#1): inherently dissonant interval, mid-low freq.
    f1, f2 = 110.0, 116.5
    fundamentals = 0.55 * np.sin(2 * np.pi * f1 * t) + 0.55 * np.sin(2 * np.pi * f2 * t)
    # Add a softer fifth above for body (square-ish via additive)
    body = 0.18 * (
        np.sin(2 * np.pi * f1 * 1.5 * t)
        + np.sin(2 * np.pi * f1 * 2.5 * t) / 3.0
    )
    sig = (fundamentals + body) * decay * fade * 0.45
    return sig.astype(np.float32)


def _synth_reward() -> np.ndarray:
    """Pleasant short chime - 2-note ascending major-3rd at ~middle register.
    For positive reinforcement on correct lesson-mode hits."""
    t, n = _t_array(140)
    decay = np.exp(-t * 14.0).astype(np.float32)
    fade = _envelope_smooth(n, attack_ms=3, release_ms=60)
    # E5 + G#5 (major third). Slight detuning prevents the "phase canceling"
    # sterility of pure sines.
    sig = (
        0.5 * np.sin(2 * np.pi * 659.25 * t)
        + 0.45 * np.sin(2 * np.pi * 830.61 * t)
    ) * decay * fade * 0.30
    return sig.astype(np.float32)
