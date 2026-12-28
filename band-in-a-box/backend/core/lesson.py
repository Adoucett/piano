"""Lesson Mode - note-by-note enforcement of a loaded ChatMIDI piece.

The lesson is a sequence of "steps" - each step is a set of pitches that
start at roughly the same time in the source piece. The player must press
exactly that set before the lesson advances. They can play wrong notes
in between (those count as misses, optionally buzz) but the lesson will
not advance until the required set is held simultaneously.

Designed to be driven from main_window's note_on signal so it integrates
cleanly with transpose, the keyboard highlight, and the wrong-note buzzer.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


# Notes whose onsets are within this window count as a single chord step.
# (Bach inventions have voices entering on the same 1/16, but rolled chords
# in Romantic music can span 50-100ms; pick a forgiving default.)
_ONSET_TOLERANCE_MS = 60


@dataclass
class _Step:
    t_ms: int                # onset time in the original sequence
    pitches: frozenset[int]  # required pitches
    bar: int = 1
    beat: float = 1.0


@dataclass
class LessonState:
    active: bool = False
    steps: list[_Step] = field(default_factory=list)
    idx: int = 0
    held_correct: set[int] = field(default_factory=set)
    hits: int = 0
    misses: int = 0
    streak: int = 0
    best_streak: int = 0


class LessonEngine:
    """Pure-Python lesson state machine. No GUI dependencies."""

    def __init__(self) -> None:
        self._state = LessonState()
        self._packet_meta: dict[str, Any] = {}

    # ---------------------------------------------------------------- API

    def load_packet(self, packet: dict[str, Any]) -> None:
        """Parse a ChatMIDI packet into a list of stepped events."""
        self._packet_meta = dict(packet.get("meta") or {})
        self._state = LessonState()
        self._state.steps = self._build_steps(packet)
        self._state.active = bool(self._state.steps)

    def reset(self) -> None:
        self._state.idx = 0
        self._state.held_correct = set()
        self._state.hits = 0
        self._state.misses = 0
        self._state.streak = 0
        self._state.best_streak = 0
        self._state.active = bool(self._state.steps)

    def stop(self) -> None:
        self._state.active = False
        self._state.held_correct = set()

    # ---- Read-only properties ----

    @property
    def active(self) -> bool:
        return self._state.active

    @property
    def total_steps(self) -> int:
        return len(self._state.steps)

    @property
    def current_idx(self) -> int:
        return self._state.idx

    @property
    def is_complete(self) -> bool:
        return self._state.idx >= len(self._state.steps)

    @property
    def hits(self) -> int:
        return self._state.hits

    @property
    def misses(self) -> int:
        return self._state.misses

    @property
    def streak(self) -> int:
        return self._state.streak

    @property
    def best_streak(self) -> int:
        return self._state.best_streak

    @property
    def packet_meta(self) -> dict[str, Any]:
        return self._packet_meta

    def expected_pitches(self) -> set[int]:
        if self.is_complete:
            return set()
        return set(self._state.steps[self._state.idx].pitches)

    def held_correct(self) -> set[int]:
        return set(self._state.held_correct)

    def current_position(self) -> tuple[int, float]:
        """Return (bar, beat) of the current target step (or 0, 0 if done)."""
        if self.is_complete:
            return 0, 0.0
        step = self._state.steps[self._state.idx]
        return step.bar, step.beat

    def current_time_ms(self) -> int:
        """Return source onset time for the current target step."""
        if self.is_complete:
            return 0
        return int(self._state.steps[self._state.idx].t_ms)

    # ---- Event handling ----

    def on_note_on(self, pitch: int) -> dict[str, Any]:
        """Process an incoming note. Returns a dict describing what happened:

            {
                "correct": bool,       # was this pitch in the expected set?
                "advanced": bool,      # did this hit complete the step?
                "completed": bool,     # is the whole lesson done now?
                "expected": set[int],  # the (post-advance) expected pitches
                "held": set[int],      # currently held targets in this step
            }
        """
        if not self._state.active or self.is_complete:
            return self._snapshot(False, False, self.is_complete)

        expected = set(self._state.steps[self._state.idx].pitches)
        is_correct = pitch in expected

        if is_correct:
            self._state.held_correct.add(pitch)
            advanced = self._state.held_correct == expected
            if advanced:
                self._state.hits += 1
                self._state.streak += 1
                self._state.best_streak = max(self._state.best_streak, self._state.streak)
                self._state.idx += 1
                self._state.held_correct = set()
        else:
            advanced = False
            self._state.misses += 1
            self._state.streak = 0

        return self._snapshot(is_correct, advanced, self.is_complete)

    def on_note_off(self, pitch: int) -> None:
        # Releasing a target note while still in this step doesn't undo the
        # progress - the user could be playing legato. We simply remove it
        # from held_correct so re-pressing is still valid.
        self._state.held_correct.discard(pitch)

    def skip_step(self) -> None:
        """Manual advance - the user gave up on this step or wants to
        practice further ahead. Doesn't count as a hit."""
        if not self.is_complete:
            self._state.idx += 1
            self._state.held_correct = set()
            self._state.streak = 0

    def go_back(self) -> None:
        if self._state.idx > 0:
            self._state.idx -= 1
            self._state.held_correct = set()
            self._state.streak = 0

    # ---- Hear-and-Play ear training ----

    def preview_steps(self, count: int) -> list[tuple[int, set[int]]]:
        """Return up to `count` upcoming steps as (t_ms, pitches) tuples, for
        the panel/scheduler to play through the Nord without advancing the
        cursor. The original spacing between steps is preserved."""
        if self.is_complete:
            return []
        end = min(self._state.idx + max(1, count), len(self._state.steps))
        sub = self._state.steps[self._state.idx:end]
        if not sub:
            return []
        # Re-zero the first step at t=0 for clean playback.
        t0 = sub[0].t_ms
        return [(s.t_ms - t0, set(s.pitches)) for s in sub]

    def expected_window(self, count: int) -> list[set[int]]:
        """Just the pitches of the next N steps (for ear-training matching)."""
        if self.is_complete:
            return []
        end = min(self._state.idx + max(1, count), len(self._state.steps))
        return [set(s.pitches) for s in self._state.steps[self._state.idx:end]]

    # ---------------------------------------------------------------- helpers

    def _snapshot(self, correct: bool, advanced: bool, completed: bool) -> dict[str, Any]:
        return {
            "correct": correct,
            "advanced": advanced,
            "completed": completed,
            "expected": self.expected_pitches(),
            "held": set(self._state.held_correct),
        }

    def _build_steps(self, packet: dict[str, Any]) -> list[_Step]:
        """Group note-on events from `raw_events` into time-aligned chord steps."""
        raw = packet.get("raw_events") or []
        # Collect note-on times and pitches
        ons: list[tuple[int, int]] = []
        for ev in raw:
            try:
                if not ev.get("on"):
                    continue
                ons.append((int(ev["t_ms"]), int(ev["p"])))
            except (KeyError, ValueError, TypeError):
                continue

        if not ons:
            # Fall back to melody + chords (synthetic timing)
            return self._build_steps_from_melody(packet)

        ons.sort(key=lambda x: x[0])
        # Sweep: group anything within _ONSET_TOLERANCE_MS into the same step.
        groups: list[list[tuple[int, int]]] = []
        for t, p in ons:
            if groups and (t - groups[-1][0][0]) <= _ONSET_TOLERANCE_MS:
                groups[-1].append((t, p))
            else:
                groups.append([(t, p)])

        # Derive bar/beat from tempo and time signature
        bpm = float(self._packet_meta.get("tempo_bpm") or 92)
        ts = str(self._packet_meta.get("time_signature") or "4/4")
        try:
            beats_per_bar = int(ts.split("/")[0])
        except (ValueError, IndexError):
            beats_per_bar = 4
        ms_per_q = 60_000.0 / max(20.0, bpm)
        # Anchor the start of the piece to t=0 of the first note-on so the
        # first step lands on bar 1 beat 1 even if there's a silent pickup.
        t0 = groups[0][0][0]

        steps: list[_Step] = []
        for g in groups:
            t_ms = g[0][0]
            pitches = frozenset(p for _t, p in g)
            beats_total = (t_ms - t0) / ms_per_q
            bar = int(beats_total // beats_per_bar) + 1
            beat = (beats_total % beats_per_bar) + 1.0
            steps.append(_Step(t_ms=t_ms, pitches=pitches, bar=bar, beat=round(beat, 2)))
        return steps

    def _build_steps_from_melody(self, packet: dict[str, Any]) -> list[_Step]:
        """Synthetic step list when raw_events is absent - one step per
        melody entry, plus chord entries merged if they share an onset."""
        bpm = float(self._packet_meta.get("tempo_bpm") or 92)
        ts = str(self._packet_meta.get("time_signature") or "4/4")
        try:
            beats_per_bar = int(ts.split("/")[0])
        except (ValueError, IndexError):
            beats_per_bar = 4
        ms_per_q = 60_000.0 / max(20.0, bpm)

        from ..analysis.notation import name_to_midi

        events_by_t: dict[tuple[int, float], set[int]] = {}
        for mel in packet.get("melody") or []:
            try:
                bar = int(mel["bar"])
                beat = float(mel["beat"])
                p = name_to_midi(str(mel["p"]))
                if p is None:
                    continue
                events_by_t.setdefault((bar, beat), set()).add(p)
            except (KeyError, ValueError, TypeError):
                continue
        for ch in packet.get("chords") or []:
            try:
                bar = int(ch["bar"])
                beat = float(ch["beat"])
                for nm in ch.get("voicing") or []:
                    p = name_to_midi(str(nm))
                    if p is not None:
                        events_by_t.setdefault((bar, beat), set()).add(p)
            except (KeyError, ValueError, TypeError):
                continue

        steps: list[_Step] = []
        for (bar, beat), pitches in sorted(events_by_t.items()):
            t_q = (bar - 1) * beats_per_bar + (beat - 1.0)
            t_ms = int(round(t_q * ms_per_q))
            steps.append(_Step(t_ms=t_ms, pitches=frozenset(pitches), bar=bar, beat=beat))
        return steps
