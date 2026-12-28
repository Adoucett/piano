"""What the player is doing, in beats: recent attacks, what still sounds, and
how today's touch compares with the usual one.

A rolling-window version of the analysis in ``logic-arranger/arranger/take.py``
(attacks, swing, accents). Note events arrive in the format produced by
:class:`backend.midi.input_listener.MidiInputListener`; the master clock keeps
the beat grid up to date through :meth:`PlayerWindow.set_grid`, so notes are
stamped with their beat as they arrive.

Two speeds of listening: :meth:`read` sums up the last bars, for writing the
next one; :meth:`loudness_now` and :meth:`silence` are for reacting inside a bar.

Everything here runs on the asyncio loop thread; there is no locking.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from statistics import mean, median

CHORD_GAP_S = 0.045      # keys this close to the one before are one chord, even rolled ...
CHORD_MAX_S = 0.090      # ... as long as the whole chord fits in this
SWING_RANGE = (0.46, 0.74)
MAX_LAG = 0.08           # beats; further off the grid than this, off-beats say nothing about swing
KEEP_BEATS = 32.0
RING_S = 12.0            # seconds a note let go under the pedal is still heard (an estimate)
LOW_HAND = 52            # keys below this are in the bass player's way


@dataclass(frozen=True)
class Attack:
    beat: float
    velocity: int        # loudest key
    size: int            # number of keys
    end: float = 0.0     # beat of its last key, for rolled chords
    low: int | None = None
    high: int | None = None


@dataclass(frozen=True)
class Feel:
    """One reading of the player, taken just before a barline."""
    loudness: float | None       # mean attack velocity, newest bar weighted; None = silent
    density: float               # attacks per bar, newest bar weighted
    swing: float | None          # where the off-beats land (0.5 straight, 0.67 triplet)
    swing_n: int                 # how many off-beats that is based on
    gap: float                   # beats since the last attack
    hits: tuple[float, ...]      # beats of the coming bar where an accent is likely
    energy: float | None = None  # loudness against the player's own normal, in spreads
    silence: float = float("inf")  # beats since anything sounded; 0 while a key is held
    register: float | None = None  # middle of what was played (MIDI pitch)
    low_hand: float = 0.0        # share of attacks reaching into the bass register
    chordal: float = 0.0         # share of attacks with three keys or more


class PlayerWindow:
    def __init__(self, touch: float = 82.0) -> None:
        """``touch`` is a first guess at the player's normal velocity; the real
        one is learned over the first few dozen attacks."""
        self._touch = touch
        self._attacks: deque[Attack] = deque()
        self.reset()

    # ----- grid (set by the clock) ----------------------------------------

    @property
    def grid(self) -> tuple[float, float, float] | None:
        """``(t_perf, beat at that time, seconds per beat)`` or None before start."""
        return None if self._t0 is None else (self._t0, self._beat0, self._spb)

    def set_grid(self, t_perf: float, beat: float, seconds_per_beat: float) -> None:
        self._t0, self._beat0, self._spb = t_perf, beat, seconds_per_beat

    def beat_at(self, t_perf: float) -> float:
        return self._beat0 + (t_perf - (self._t0 or 0.0)) / self._spb

    def reset(self) -> None:
        self._attacks.clear()
        self._t0: float | None = None
        self._beat0, self._spb = 0.0, 0.5
        self._held: dict[int, float] = {}        # keys down now, and when they were struck
        self._ringing: dict[int, float] = {}     # let go, but caught by the pedal
        self._pedal = False
        self._last_off = float("-inf")
        self._usual, self._spread, self._heard = self._touch, 11.0, 0

    # ----- input ----------------------------------------------------------

    def feed(self, ev: dict) -> None:
        """Take one listener event. Besides notes and the pedal there are two of our own:
        ``state`` says what was already down when listening began, ``gone`` that the
        piano was unplugged, so no note-off will come for what it held."""
        kind, t = ev.get("kind"), ev["t_perf"]
        beat = None if self._t0 is None else self.beat_at(t)
        if kind == "note_on" and int(ev["velocity"]) > 0:
            pitch = ev.get("pitch")
            if beat is not None:
                self.add(beat, int(ev["velocity"]), pitch)
            if pitch is not None:
                self._held[pitch] = t
                self._ringing.pop(pitch, None)
        elif kind in ("note_on", "note_off"):        # a note-on of velocity 0 is a note-off
            self.release(beat, ev.get("pitch"))
        elif kind == "sustain":
            self._pedal = bool(ev.get("pressed"))
            if not self._pedal and self._ringing:
                self._ringing.clear()
                self._went_quiet(beat)
        elif kind == "state":
            self._held, self._pedal = dict(ev["keys"]), bool(ev["pedal"])
        elif kind == "gone" or (kind == "cc" and ev.get("controller") in (120, 123)):
            self.let_go(beat)

    def add(self, beat: float, velocity: int, pitch: int | None = None) -> None:
        a = self._attacks
        last = a[-1] if a else None
        if last and 0 <= beat - last.end < CHORD_GAP_S / self._spb and beat - last.beat < CHORD_MAX_S / self._spb:
            keys = [p for p in (last.low, last.high, pitch) if p is not None]
            a[-1] = Attack(last.beat, max(last.velocity, velocity), last.size + 1, beat,
                           min(keys, default=None), max(keys, default=None))
        else:
            if last:
                self._learn(last.velocity)
            a.append(Attack(beat, velocity, 1, beat, pitch, pitch))
        while a and a[0].beat < beat - KEEP_BEATS:
            a.popleft()

    def release(self, beat: float | None, pitch: int | None) -> None:
        struck = self._held.pop(pitch, None)
        if struck is None:
            return
        if self._pedal:
            self._ringing[pitch] = struck
        self._went_quiet(beat)

    def let_go(self, beat: float | None) -> None:
        """Nothing is held any more, whatever we were told before."""
        was = bool(self._held or self._ringing)
        self._held.clear()
        self._ringing.clear()
        self._pedal = False
        if was:
            self._went_quiet(beat)

    def _went_quiet(self, beat: float | None) -> None:
        if beat is not None and not self._held and not self._ringing:
            self._last_off = beat

    def _learn(self, velocity: int) -> None:
        # Quicker at first, then slow: a loud chorus must not become the new normal.
        self._heard += 1
        rate = max(1 / (self._heard + 40), 1 / 300)
        self._usual += rate * (velocity - self._usual)
        self._spread += rate * (1.25 * abs(velocity - self._usual) - self._spread)

    # ----- reacting inside the bar ------------------------------------------

    @property
    def heard(self) -> int:
        """How many attacks so far."""
        return self._heard

    @property
    def usual(self) -> float:
        """The velocity that counts as normal. Partly the given touch, so that
        someone who plays softly all night still gets a soft band."""
        return 0.6 * self._usual + 0.4 * self._touch

    @property
    def spread(self) -> float:
        return min(16.0, max(7.0, self._spread))

    def energy_of(self, loudness: float) -> float:
        return (loudness - self.usual) / self.spread

    def loudness_now(self, now: float, tau: float = 1.5) -> float | None:
        """Loudness this very moment; None if nothing was struck for three beats."""
        total = weight = 0.0
        newest = float("-inf")
        for a in reversed(self._attacks):
            if a.beat > now:
                continue
            if a.beat < now - 4 * tau:
                break
            newest = max(newest, a.beat)
            w = math.exp((a.beat - now) / tau)
            total, weight = total + w * a.velocity, weight + w
        return total / weight if weight and now - newest < 3 else None

    def last_attack(self, now: float) -> Attack | None:
        return next((a for a in reversed(self._attacks) if a.beat <= now), None)

    def attacks_between(self, start: float, end: float) -> list[Attack]:
        return [a for a in self._attacks if start <= a.beat < end]

    def silence(self, now: float) -> float:
        """Beats since anything sounded; 0 while a key is down, however long, or
        while the pedal keeps notes ringing. A lost note-off is not guessed at here:
        :meth:`let_go` clears it when the piano goes away."""
        if self._held:
            return 0.0
        faded = float("-inf")
        if self._ringing:                            # the strings die away under a pedal held for good
            faded = self.beat_at(max(self._ringing.values()) + RING_S)
            if now < faded:
                return 0.0
        last = self.last_attack(now)
        if last is None:
            return float("inf")
        return max(0.0, min(now - last.beat, now - max(self._last_off, faded)))

    @property
    def keys_held(self) -> tuple[int, ...]:
        """Keys physically down."""
        return tuple(sorted(self._held))

    @property
    def pedal_held(self) -> tuple[int, ...]:
        """Notes let go of that the pedal keeps."""
        return tuple(sorted(self._ringing))

    def is_accent(self, a: Attack, margin: float = 1.3) -> bool:
        """Does it stand out from the last four bars?"""
        before = [b.velocity for b in self.attacks_between(a.beat - 16, a.beat)]
        if len(before) < 8:
            return a.velocity >= self._usual + margin * self.spread
        mid = median(before)
        return a.velocity >= mid + margin * max(7.0, 1.48 * median(abs(v - mid) for v in before))

    # ----- the last bars ----------------------------------------------------

    def read(self, now: float, beats_per_bar: int = 4) -> Feel:
        """Sum up the two bars before beat ``now``; the newest counts double."""
        bpb = beats_per_bar
        bars = [self.attacks_between(now - (k + 1) * bpb, now - k * bpb) for k in range(4)]
        new, old = bars[0], bars[1]
        both = old + new
        loud = None
        if both:
            w = [1] * len(old) + [2] * len(new)
            loud = sum(a.velocity * k for a, k in zip(both, w)) / sum(w)
        swing, n = self._swing(both)
        last = self.last_attack(now)
        keys = [p for a in both for p in (a.low, a.high) if p is not None]
        return Feel(
            loudness=loud,
            density=(len(old) + 2 * len(new)) / 3,
            swing=swing,
            swing_n=n,
            gap=now - last.beat if last is not None else float("inf"),
            hits=self._likely_accents(bars, bpb),
            energy=None if loud is None else self.energy_of(loud),
            silence=self.silence(now),
            register=median(keys) if keys else None,
            low_hand=mean(a.low is not None and a.low < LOW_HAND for a in both) if both else 0.0,
            chordal=mean(a.size >= 3 for a in both) if both else 0.0,
        )

    @staticmethod
    def _swing(attacks: list[Attack]) -> tuple[float | None, int]:
        # Measured against the player's own on-beats, so a constant delay
        # (audio buffer, laid-back touch) is not mistaken for more swing.
        frac = [a.beat % 1 for a in attacks]
        on = [f - 1 if f > 0.5 else f for f in frac if f < 0.12 or f > 0.88]
        lag = median(on) if len(on) >= 3 else 0.0
        if abs(lag) > MAX_LAG:
            return None, 0
        off = [f - lag for f in frac if SWING_RANGE[0] < f - lag < SWING_RANGE[1]]
        return (median(off), len(off)) if len(off) >= 2 else (None, len(off))

    @staticmethod
    def _likely_accents(bars: list[list[Attack]], bpb: int) -> tuple[float, ...]:
        """Spots accented in two of the last three bars, or in every other bar
        (``bars[0]`` is the newest). At most the two strongest."""
        recent = [a for b in bars[:3] for a in b]
        if len(recent) < 6:
            return ()
        chords_stand_out = mean(a.size >= 3 for a in recent) < 0.5
        weight = lambda a: a.velocity + (4 if chords_stand_out and a.size >= 3 else 0)
        mid = median(weight(a) for a in recent)
        spread = 1.48 * median(abs(weight(a) - mid) for a in recent)
        level = mid + max(9.0, 0.9 * spread)
        seen: list[dict[float, float]] = []
        for bar in bars:
            spots: dict[float, float] = {}
            for a in bar:
                if weight(a) >= level:
                    p = round((a.beat % bpb) * 2) / 2 % bpb      # nearest eighth; swing comes later
                    spots[p] = max(spots.get(p, 0.0), weight(a))
            seen.append(spots)
        strength: dict[float, float] = {}
        for p in {p for s in seen for p in s}:
            if sum(p in s for s in seen[:3]) >= 2 or (p in seen[1] and p in seen[3]):
                strength[p] = sum(s.get(p, 0.0) for s in seen)
        return tuple(sorted(sorted(strength, key=lambda p: -strength[p])[:2]))
