"""Live chord evidence from raw MIDI events: note-on/off, sustain pedal, and segmentation.

Turns a stream of ``(t_seconds, midi_bytes)`` into harmonic ``Segment`` objects
with pitch-class weights, lowest-note info, and soft log-likelihoods over all 84
canonical chord classes. Pure and deterministic: uses only event timestamps,
never wall-clock time.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .chords import score_pitch_classes

RING_TAU_S = 2.0        # exponential decay constant for pedal-sustained notes
MAX_RING_S = 8.0        # beyond this, a pedal-held note is considered faded
SILENCE_GAP_S = 4.0     # gap of silence that signals a possible new tune
MIN_SEG_S = 0.35        # minimum adaptive segment duration before splitting on harmonic shift
MAX_SEG_S = 0.65        # short harmonic frame (~half-bar at 185 BPM); HMM stay handles slower tempos
CHORD_CLUSTER_S = 0.08  # notes within 80ms belong to the same rolled/struck chord
MELODY_MIDI = 72        # above C5, notes are more likely melody/passing than harmony
BASS_MIDI = 55          # below G3, notes are strong bass/root indicators


@dataclass(frozen=True)
class Segment:
    t_start: float
    t_end: float
    pc_weights: np.ndarray     # float32[12]
    low_midi: int | None
    low_pc: int | None
    log_lik: np.ndarray        # float32[84]
    unknown_ll: float
    n_notes: int
    from_grid: bool = False


class MidiEvidence:
    """Incremental MIDI-to-chord-segment extractor with bounded memory."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._held: dict[int, tuple[float, int]] = {}     # pitch -> (t_on, vel)
        self._ringing: dict[int, tuple[float, int]] = {}  # pitch -> (t_on, vel) under pedal
        self._pedal = False
        self._last_event_t: float | None = None
        self._last_note_t: float | None = None

        # Optional bar grid hint: (t_bar, spb, meter)
        self._grid: tuple[float, float, int] | None = None
        self._next_grid_t: float | None = None

        # Current accumulating segment
        self._seg_start: float | None = None
        self._seg_pc = np.zeros(12, dtype=np.float32)
        self._seg_low_midi: int | None = None
        self._seg_low_weight: float = 0.0
        self._seg_notes: int = 0
        self._last_cluster_t: float | None = None
        self._cluster_pc = np.zeros(12, dtype=np.float32)

    def set_bar(self, t: float, spb: float, meter: int = 4) -> list[Segment]:
        """Record an optional barline hint from the band clock."""
        if spb <= 0.05 or meter < 1:
            return []
        self._grid = (t, spb, meter)
        half_bar = 0.5 * meter * spb
        self._next_grid_t = t + half_bar
        out: list[Segment] = []
        if self._seg_start is not None and self._seg_notes > 0 and t - self._seg_start >= 0.2:
            seg = self._flush(t, from_grid=True)
            if seg is not None:
                out.append(seg)
        return out

    def let_go(self, t: float | None = None) -> list[Segment]:
        """All notes off (e.g. keyboard unplugged or MIDI panic)."""
        self._held.clear()
        self._ringing.clear()
        self._pedal = False
        if t is not None and self._seg_start is not None and self._seg_notes > 0:
            seg = self._flush(t, from_grid=False)
            return [seg] if seg is not None else []
        return []

    def feed(self, t: float, raw: bytes | bytearray | list[int]) -> tuple[list[Segment], bool]:
        """Feed one MIDI message. Returns ``(new_segments, silence_gap)``."""
        if not raw or len(raw) < 2:
            return [], False
        status = raw[0]
        if status >= 0xF0:
            return [], False
        kind = status & 0xF0
        a = raw[1]
        b = raw[2] if len(raw) > 2 else 0

        segments: list[Segment] = []
        silence_gap = False

        # Check for long silence before a new note-on
        if kind == 0x90 and b > 0:
            if self._last_note_t is not None and t - self._last_note_t >= SILENCE_GAP_S:
                # Only a true silence gap if nothing is physically held and pedal isn't freshly ringing
                ring_alive = any(t - ton < MAX_RING_S for ton, _ in self._ringing.values())
                if not self._held and not ring_alive:
                    silence_gap = True
                    if self._seg_start is not None and self._seg_notes > 0:
                        seg = self._flush(self._last_note_t + 0.25, from_grid=False)
                        if seg is not None:
                            segments.append(seg)
                    self._reset_accumulator()

            # Check grid boundary flush
            if self._next_grid_t is not None and t >= self._next_grid_t and self._grid is not None:
                if self._seg_start is not None and self._seg_notes > 0:
                    seg = self._flush(self._next_grid_t, from_grid=True)
                    if seg is not None:
                        segments.append(seg)
                _, spb, meter = self._grid
                half_bar = 0.5 * meter * spb
                while self._next_grid_t <= t:
                    self._next_grid_t += half_bar

            # Adaptive segmentation when no grid is active:
            # Flush on MAX_SEG_S, or when a new harmony-register note arrives after MIN_SEG_S
            # with a clear onset gap (> 0.18s) and introduces an unrepresented pitch class.
            if self._seg_start is not None and self._seg_notes > 0 and self._grid is None:
                elapsed = t - self._seg_start
                gap = (t - self._last_cluster_t) if self._last_cluster_t is not None else 0.0
                if gap > CHORD_CLUSTER_S:
                    if elapsed >= MAX_SEG_S:
                        seg = self._flush(t, from_grid=False)
                        if seg is not None:
                            segments.append(seg)
                    elif elapsed >= MIN_SEG_S and gap >= 0.18 and self._seg_notes >= 3 and a <= 68:
                        pc_in = a % 12
                        cur_norm = float(self._seg_pc.sum())
                        if cur_norm > 0 and self._seg_pc[pc_in] / cur_norm < 0.03:
                            seg = self._flush(t, from_grid=False)
                            if seg is not None:
                                segments.append(seg)

            # Record note-on
            self._held[a] = (t, b)
            self._ringing.pop(a, None)
            self._add_note_to_segment(t, a, b)
            self._last_note_t = t

        elif kind in (0x80, 0x90):  # note-off
            info = self._held.pop(a, None)
            if info is not None and self._pedal:
                self._ringing[a] = info

        elif kind == 0xB0:
            if a == 64:  # sustain pedal
                pressed = b >= 64
                if self._pedal and not pressed:
                    self._ringing.clear()
                self._pedal = pressed
            elif a == 120 or a >= 123:  # all sound off / all notes off
                self._held.clear()
                self._ringing.clear()
            elif a == 121:  # reset all controllers
                self._pedal = False
                self._ringing.clear()

        self._last_event_t = t
        return segments, silence_gap

    def flush_pending(self) -> Segment | None:
        """Peek/flush the current accumulating segment if it has enough evidence (for batch/end-of-stream)."""
        if self._seg_start is None or self._seg_notes == 0:
            return None
        t_end = self._last_event_t if self._last_event_t is not None else self._seg_start + 0.5
        return self._flush(max(t_end, self._seg_start + 0.1), from_grid=self._grid is not None)

    def _add_note_to_segment(self, t: float, pitch: int, vel: int) -> None:
        if self._seg_start is None:
            self._seg_start = t
            # Seed with currently held/ringing notes at reduced weight so sustained
            # harmony under a melody line is still heard.
            for p, (ton, v) in self._held.items():
                if p != pitch:
                    w = self._note_weight(p, v) * 0.45 * math.exp(-max(0.0, t - ton) / (RING_TAU_S * 1.5))
                    self._seg_pc[p % 12] += w
                    if p <= BASS_MIDI and (self._seg_low_midi is None or p < self._seg_low_midi):
                        self._seg_low_midi = p
                        self._seg_low_weight = max(self._seg_low_weight, 0.5)
            for p, (ton, v) in list(self._ringing.items()):
                age = t - ton
                if age > MAX_RING_S:
                    del self._ringing[p]
                    continue
                if p != pitch:
                    w = self._note_weight(p, v) * 0.30 * math.exp(-max(0.0, age) / RING_TAU_S)
                    self._seg_pc[p % 12] += w

        w = self._note_weight(pitch, vel)
        self._seg_pc[pitch % 12] += w
        self._seg_notes += 1
        self._last_cluster_t = t
        if pitch <= BASS_MIDI:
            if self._seg_low_midi is None or pitch < self._seg_low_midi:
                self._seg_low_midi = pitch
            self._seg_low_weight = min(1.0, self._seg_low_weight + 0.6)
        elif self._seg_low_midi is None or pitch < self._seg_low_midi:
            self._seg_low_midi = pitch

    @staticmethod
    def _note_weight(pitch: int, vel: int) -> float:
        vel_w = 0.5 + 0.5 * (max(1, min(127, vel)) / 127.0)
        reg_w = 0.45 if pitch > MELODY_MIDI else 1.0
        return vel_w * reg_w

    def _flush(self, t_end: float, from_grid: bool) -> Segment | None:
        if self._seg_start is None or self._seg_notes == 0:
            self._reset_accumulator()
            return None
        pc_w = self._seg_pc.copy()
        low_midi = self._seg_low_midi
        low_pc = (low_midi % 12) if (low_midi is not None and low_midi <= BASS_MIDI) else None
        low_weight = self._seg_low_weight if low_pc is not None else 0.0
        log_lik, unknown_ll = score_pitch_classes(pc_w, low_pc=low_pc, low_weight=low_weight)
        seg = Segment(
            t_start=self._seg_start,
            t_end=max(t_end, self._seg_start),
            pc_weights=pc_w,
            low_midi=low_midi,
            low_pc=low_pc,
            log_lik=log_lik,
            unknown_ll=unknown_ll,
            n_notes=self._seg_notes,
            from_grid=from_grid,
        )
        self._reset_accumulator()
        return seg

    def _reset_accumulator(self) -> None:
        self._seg_start = None
        self._seg_pc.fill(0.0)
        self._seg_low_midi = None
        self._seg_low_weight = 0.0
        self._seg_notes = 0
        self._last_cluster_t = None
