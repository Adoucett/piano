"""Hearing the chord the pianist is playing, for Jam Mode.

Turns note-on/off and sustain events into a running estimate of the current
chord with a confidence. It never names a tune, and it never pretends to be
sure: :meth:`HarmonyEar.read` returns ``chord=None`` until the evidence is
strong enough, so the band can fall back to roots or the written vamp.

It reuses the chord templates in :mod:`backend.recognition.chords`, so a
rootless voicing with tensions is scored the way the recogniser would score it,
but there is no tune index and nothing here can reach the band's output, the
transport or the chart. Pure and deterministic: only event timestamps are used,
never the wall clock, so a replay gives the same hearing every time.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from ..analysis.changes import ParsedChord, parse_chord_symbol
from .harmony import harmony_of

# Imported lazily (see ``_chords``): ``recognition`` pulls in the songbook index,
# which imports the engine, so importing it here at load time would be circular.
_C = None


def _chords():
    global _C
    if _C is None:
        from ..recognition import chords as module
        _C = module
    return _C

RING = 0.55             # a note the pedal is holding counts this much toward the chord
TAIL_S = 2.0            # a released note fades over about this long
MELODY_MIDI = 72        # above here, a note is more likely melody than harmony
BASS_MIDI = 47          # down here (B2) the lowest note says what the root is
MAYBE_MIDI = 64         # up to here (E4) it may, less and less: it can be the bottom of a voicing without a root
MIN_NOTES = 3           # fewer keys sounding than this: say nothing
RECENT_S = 0.9          # a note let go still counts as sounding for this long
CHORD_S = 2.2           # ... and those of a chord struck short, this long after he last struck it
TOGETHER_S = 0.09       # keys struck within this are one chord
STALE = 0.25            # what was let go before his latest chord counts this much
LOW_S = 3.0             # a low note stays the bass of what he plays for this long
Q_SUS, MINOR = 5, (1, 3, 4)    # places in recognition.chords.QUALITIES
FITS = 0.5              # a chord this close to the best reading explains what he plays as well
MIN_LLR = 1.5           # the best chord must beat "no chord" by at least this
MIN_MARGIN = 0.45       # ... and beat the best chord of any other root by this, so the root is clear


@dataclass(frozen=True)
class Heard:
    chord: ParsedChord | None    # None while unsure
    symbol: str                  # "" while unsure
    root_pc: int                 # -1 while there is nothing to hear
    quality: int                 # index into recognition.chords.QUALITIES, or -1
    confidence: float            # 0..1, the posterior of the best chord
    bass_pc: int | None          # the lowest note's pitch class, if it is down in the bass
    scores: np.ndarray | None = field(default=None, compare=False, repr=False)    # of every chord, when there was something to hear

    def fits(self, chord: ParsedChord) -> bool:
        """Could he be playing this one? A voicing without a root fits several chords,
        so this is much easier to satisfy than being the best reading."""
        if self.scores is None:
            return False
        i, h = _chord_id(chord.raw), harmony_of(chord)
        behind = 99.0 if i is None else float(self.scores.max() - self.scores[i])
        same_third = h.third is None or self.quality in (Q_SUS, -1) or (h.third == 3) == (self.quality in MINOR)
        if self.root_pc == h.root and same_third or self.bass_pc == h.bass and behind < 2 * FITS:
            return True                          # the same chord in other clothes, or his left hand agrees
        return behind <= FITS


@lru_cache(maxsize=1024)
def _chord_id(symbol: str) -> int | None:
    return _chords().symbol_to_chord_id(symbol)


_UNSURE = Heard(None, "", -1, -1, 0.0, None)


def _says_root(low: int) -> float:
    return 1.0 if low <= BASS_MIDI else 0.8 - 0.35 * (low - BASS_MIDI) / (MAYBE_MIDI - BASS_MIDI)


def _weight(pitch: int, vel: int) -> float:
    v = 0.5 + 0.5 * max(1, min(127, vel)) / 127.0
    return v * (0.45 if pitch > MELODY_MIDI else 1.0)


class HarmonyEar:
    """Fed the same event dicts as :class:`~backend.engine.player_window.PlayerWindow`."""

    def __init__(self, tau: float = TAIL_S, min_llr: float = MIN_LLR, min_margin: float = MIN_MARGIN) -> None:
        self._tau, self._min_llr, self._min_margin = tau, min_llr, min_margin
        self.reset()

    def reset(self) -> None:
        self._held: dict[int, tuple[float, int]] = {}      # pitch -> (t, velocity), keys down now
        self._ring: dict[int, tuple[float, int]] = {}      # pitch -> (t, velocity), held by the pedal
        self._gone: deque[tuple[float, int, int, float]] = deque()  # (t, pitch, velocity, struck at) let go, fading
        self._strikes: deque[tuple[float, int]] = deque(maxlen=8)
        self.struck = -math.inf                            # when he last struck a chord
        self._since = -math.inf                            # when this harmony began: striking it again is not a new one
        self._pcs: set[int] = set()                        # what it has consisted of
        self._low: tuple[float, int] | None = None         # its lowest note, if that was down in the bass
        self._pedal = False
        self._t = 0.0

    # ----- taking in events ---------------------------------------------------

    def feed(self, ev: dict) -> None:
        kind = ev.get("kind")
        t = float(ev.get("t_perf", self._t))
        self._t = max(self._t, t)
        if kind == "note_on" and int(ev.get("velocity", 0)) > 0:
            p = ev.get("pitch")
            if p is not None:
                self._held[int(p)] = (t, int(ev["velocity"]))
                self._ring.pop(int(p), None)
                self._strike(int(p), t)
        elif kind in ("note_on", "note_off"):              # note-on of velocity 0 is a note-off
            p = ev.get("pitch")
            if p is not None:
                self._release(int(p), t)
        elif kind == "sustain":
            self._pedal = bool(ev.get("pressed"))
            if not self._pedal:                            # pedal up: let the ringing notes fade
                for p, (on, v) in self._ring.items():
                    self._gone.append((t, p, v, on))
                self._ring.clear()
        elif kind == "state":                              # what was already down when listening began
            self._held = {int(p): (t, 80) for p in dict(ev.get("keys", {}))}
            self._pedal = bool(ev.get("pedal"))
        elif kind == "gone" or (kind == "cc" and ev.get("controller") in (120, 123)):
            self._held.clear()
            self._ring.clear()
            self._gone.clear()
            self._pedal = False
        self._trim()

    def _release(self, pitch: int, t: float) -> None:
        info = self._held.pop(pitch, None)
        if info is None:
            return
        if self._pedal:
            self._ring[pitch] = info
        else:
            self._gone.append((t, pitch, info[1], info[0]))

    def _strike(self, pitch: int, t: float) -> None:
        self._strikes.append((t, pitch))
        lately = [(on, p) for on, p in self._strikes if t - on <= TOGETHER_S]
        pcs, began = {p % 12 for _, p in lately}, min(on for on, _ in lately)
        if len(pcs) >= MIN_NOTES:                          # a chord, not a line
            self.struck = began
            if began - self._since > TOGETHER_S and not pcs <= self._pcs:
                self._since, self._pcs, self._low = began, set(), None       # another one: what went before is old
                for on, p in lately:
                    self._bass(p, on)
            self._pcs |= pcs
        self._bass(pitch, t)

    def _bass(self, pitch: int, t: float) -> None:
        if pitch <= MAYBE_MIDI and (self._low is None or pitch <= self._low[1] or t - self._low[0] > LOW_S):
            self._low = (t, pitch)

    def _trim(self) -> None:
        cut = self._t - 4 * self._tau
        while self._gone and self._gone[0][0] < cut:
            self._gone.popleft()

    # ----- the current best reading -------------------------------------------

    def read(self, now: float | None = None) -> Heard:
        now = self._t if now is None else max(now, self._t)
        pc = np.zeros(12, dtype=np.float32)
        sounding: set[int] = set()
        age_of = lambda on: STALE if on < self._since else 1.0
        for p, (_, v) in self._held.items():
            pc[p % 12] += _weight(p, v)
            sounding.add(p)
        for p, (on, v) in self._ring.items():
            pc[p % 12] += RING * _weight(p, v) * age_of(on)
            sounding.add(p)
        for t, p, v, on in self._gone:
            age = now - t
            if age >= 0:
                pc[p % 12] += 0.7 * _weight(p, v) * math.exp(-age / self._tau) * age_of(on)
                if on >= self._since and (age < RECENT_S or now - self.struck < CHORD_S):   # played short, but he did play it
                    sounding.add(p)

        if len(sounding) < MIN_NOTES or float(pc.sum()) < 0.6:
            return _UNSURE
        c = _chords()
        low_pc = self._low[1] % 12 if self._low is not None and now - self._low[0] <= LOW_S else None
        sure = low_pc is not None and self._low[1] <= BASS_MIDI
        ll, unk = c.score_pitch_classes(pc, low_pc=low_pc, low_weight=0.0 if low_pc is None else _says_root(self._low[1]))
        # Whether a chord *fits* is asked more kindly: that low note may not be the root.
        kind = ll if sure or low_pc is None else c.score_pitch_classes(pc)[0]
        top = int(ll.argmax())
        root, qual = top // c.N_QUAL, top % c.N_QUAL
        # Sure there is a chord (beats "no chord"), and sure of the root (beats any other root).
        llr = float(ll[top]) - float(unk)
        other = max((float(ll[i]) for i in range(len(ll)) if i // c.N_QUAL != root), default=-1e9)
        margin = float(ll[top]) - other
        conf = round(min(1.0, max(0.0, margin / 1.2)), 3)
        if llr < self._min_llr or margin < self._min_margin:
            return Heard(None, "", root, qual, conf, low_pc, kind)
        chord = parse_chord_symbol(c.chord_name(top))
        if chord is None:
            return _UNSURE
        return Heard(chord, c.chord_name(top), root, qual, conf, low_pc, kind)


__all__ = ["HarmonyEar", "Heard"]
