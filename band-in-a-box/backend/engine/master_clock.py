"""Asyncio master clock that drives the backing band bar by bar.

Architecture:

- One ``MasterClock`` per process, owned by the playback API.
- :meth:`start` kicks off a coroutine that walks the chord list cyclically.
- For each bar:
    1. Notify subscribers via ``on_bar_start(bar_idx, chord_symbol,
       scale_root, scale_name)``.
    2. Ask the active style module for the bar's events.
    3. Schedule each event against ``loop.time()``. Bars sit on one
       continuous grid, so lateness never adds up from bar to bar.
    4. Wait until the bar ends, then advance.
- A style object with ``bar_events(BarContext)`` (see ``style_reactive``)
  gets the whole bar in one call. If it also has ``lookahead_beats``, its
  next bar is written that long before the barline.
- :meth:`set_bpm` and :meth:`set_style` update the running clock; the
  changes apply on the *next* bar boundary, so we never break a phrase
  in half.
- :meth:`stop` cancels the task and quiets every channel.

Channel routing is supplied by the caller via the ``dispatch_*`` callables
so this module stays decoupled from MIDI/FluidSynth specifics. Tests can
swap in collector callbacks to inspect what would have played.
"""
from __future__ import annotations

import asyncio
import heapq
import itertools
import logging
import time
from collections import deque
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Any, Awaitable, Callable, Iterable, Mapping, Optional

from ..analysis import scales as scales_mod
from ..analysis.changes import ParsedChord, scale_for_chord
from ..analysis.song_form import FormBar, SongForm
from .player_window import PlayerWindow
from .style_base import StyleEvent
from .style_engine import default_voicing_for_style, get_style
from .style_reactive import BarContext


log = logging.getLogger("nordlm.backend.engine.master_clock")

# asyncio wakes up to a millisecond or two late, so sleep short and spin the rest.
_SPIN_S = 0.0015
# A drum stroke later than this is left out.
_TOO_LATE_S = 0.06
# Queue marker: let the style react inside the bar.
_CHECK: Any = object()
# Further behind than this (laptop slept, debugger), restart the grid from now.
_MAX_BEHIND_S = 0.25
# A note this close to the barline belongs to the downbeat.
_REWRITE_S = 0.012               # room between two notes to write a bar again
_DOWNBEAT_MS = 40


def _perf(loop: asyncio.AbstractEventLoop) -> float:
    """perf_counter, or the pretended one of a loop that only pretends to wait."""
    return getattr(loop, "perf_counter", time.perf_counter)()


# ---------------------------------------------------------------------------
# Beat splitting for multi-chord bars
# ---------------------------------------------------------------------------

def _split_bar_beats(beats_per_bar: int, n_chords: int) -> list[int]:
    """Split ``beats_per_bar`` evenly across ``n_chords`` chords.

    Rules (4/4 examples):
      - 1 chord:  [4]                — full bar
      - 2 chords: [2, 2]             — two half bars
      - 3 chords: [2, 1, 1]          — first chord (the downbeat) gets more
      - 4 chords: [1, 1, 1, 1]       — one beat each

    For ``n_chords > beats_per_bar`` we cap chord_count at beats_per_bar
    (each chord gets one beat) so we never assign zero beats.
    """
    bpb = max(1, int(beats_per_bar))
    n = max(1, int(n_chords))
    if n >= bpb:
        return [1] * bpb
    if n == 1:
        return [bpb]
    if n == 2:
        first = bpb // 2 + (bpb % 2)  # bias downbeat for odd bars (e.g. 3/4 -> [2, 1])
        return [first, bpb - first]
    if n == 3:
        # Downbeat gets the "extra" beats; the rest split the tail evenly.
        first = bpb - (n - 1)
        if first < 1:
            first = 1
        return [first] + [1] * (n - 1)
    # n >= 4 and bpb > n: distribute remainder starting from the downbeat.
    base = bpb // n
    extra = bpb % n
    out = [base + (1 if i < extra else 0) for i in range(n)]
    return out


# ---------------------------------------------------------------------------
# Transpose helper
# ---------------------------------------------------------------------------

def transpose_chord(chord: ParsedChord, semitones: int) -> ParsedChord:
    """Return a new ParsedChord with its root (and slash bass, if any)
    shifted by ``semitones``; the quality is preserved verbatim.

    The shifted pitch class is spelled using the convention implied by
    the new root (sharp / flat / mixed via :func:`scales.pc_to_name`).
    """
    if not semitones:
        return chord
    root_pc = scales_mod.root_to_pc(chord.root)
    if root_pc is None:
        return chord
    new_root_pc = (root_pc + int(semitones)) % 12
    # Preserve the original accidental convention where possible: if the
    # original root was flat, keep flats; sharp, keep sharps; natural -> mixed.
    new_root = scales_mod.pc_to_name(new_root_pc, root_for_spelling=chord.root)
    new_bass = chord.bass
    if chord.bass:
        bass_pc = scales_mod.root_to_pc(chord.bass)
        if bass_pc is not None:
            new_bass = scales_mod.pc_to_name(
                (bass_pc + int(semitones)) % 12,
                root_for_spelling=chord.bass,
            )
    return ParsedChord(raw=chord.raw, root=new_root, quality=chord.quality, bass=new_bass)


# ---------------------------------------------------------------------------
# Public callbacks
# ---------------------------------------------------------------------------

OnEvent = Callable[[StyleEvent], None]
# on_bar_start(bar_idx, chord, scale_root, scale_name, form_bar)
# `form_bar` is the FormBar from the SongForm (if available) so the
# subscriber can read source_bar / section_label / ending / coda / fine
# without re-parsing. May be None for chords-as-list mode.
OnBarStart = Callable[
    [int, ParsedChord, str, str, Optional[FormBar]],
    Optional[Awaitable[None]],
]
# on_chord_change(**kwargs) - emitted at the start of every chord (including
# the first chord of every bar, where it lines up with on_bar_start). The
# payload includes bar, beat_offset, chord, scale_root, scale_name,
# chord_index_in_bar, chord_count_in_bar so the frontend can switch the
# scale highlight on every sub-bar chord.
OnChordChange = Callable[..., Optional[Awaitable[None]]]


@dataclass
class _Pending:
    """Bar-boundary changes that haven't been applied yet."""
    bpm: int | None = None
    style: str | None = None
    voicing: str | None = None
    # NB: `bars` is the v2 multi-chord shape (list of ParsedChord lists per
    # bar). The legacy single-chord-per-bar list is still accepted by
    # set_chords / start which wrap each chord in its own bar.
    bars: list[list[ParsedChord]] | None = None
    song_form: "SongForm | None" = None
    beats_per_bar: int | None = None
    # Live transpose (semitones, -12..12). Applies on next bar boundary.
    transpose: int | None = None
    # Seek target (0-indexed source bar). Applies on next bar boundary.
    next_bar_idx: int | None = None


# Per-instrument mute is a live state — no need to defer to a bar boundary.
@dataclass
class _Mute:
    drums: bool = False
    bass: bool = False
    piano: bool = False


@dataclass
class ClockStats:
    """Recent timing, for reports: how late notes left, how long bars took to write."""
    late_ms: deque[float] = field(default_factory=lambda: deque(maxlen=50_000))
    build_ms: deque[float] = field(default_factory=lambda: deque(maxlen=5_000))
    skipped: int = 0             # drum strokes left out because they were too late
    restarts: int = 0            # times the grid had to start again after a stall
    rewritten: int = 0           # bars written ahead and then changed

    def summary(self) -> dict[str, float | int]:
        out: dict[str, float | int] = {"notes": len(self.late_ms), "skipped": self.skipped,
                                       "restarts": self.restarts, "rewritten": self.rewritten}
        for name, xs in (("late", sorted(self.late_ms)), ("build", sorted(self.build_ms))):
            if xs:
                at = lambda q: round(xs[min(len(xs) - 1, int(q * len(xs)))], 3)
                out |= {f"{name}_p50": at(.5), f"{name}_p95": at(.95), f"{name}_p99": at(.99), f"{name}_max": round(xs[-1], 3)}
        return out


@dataclass
class _Ahead:
    """The next bar, written before its barline. Until then it is only a proposal:
    a change of tempo, chart or style takes it back, except what has sounded."""
    key: tuple
    events: list[StyleEvent]
    undo: Callable[[], None] | None = None
    held_back: list[StyleEvent] = field(default_factory=list)    # pickups kept, a change was waiting
    sounded: list[tuple[StyleEvent, int]] = field(default_factory=list)      # pickups out, and the key sent


# ---------------------------------------------------------------------------
# Master clock
# ---------------------------------------------------------------------------

class MasterClock:
    """Drives one bar of style events at a time.

    Constructor wires four callbacks:

    - ``on_piano_event`` / ``on_bass_event`` / ``on_drum_event`` are called
      for the *note_on* of every event with the matching ``channel_kind``.
      The clock schedules its own delayed *note_off* via separate tasks.
    - ``on_bar_start`` is invoked at the top of every bar before any of the
      bar's events are dispatched. It may be sync or async.
    """

    def __init__(
        self,
        *,
        on_piano_on: Callable[[int, int], None],
        on_piano_off: Callable[[int], None],
        on_bass_on: Callable[[int, int], None],
        on_bass_off: Callable[[int], None],
        on_drum_on: Callable[[int, int], None],
        on_drum_off: Callable[[int], None],
        on_bar_start: OnBarStart | None = None,
        on_chord_change: OnChordChange | None = None,
        on_count_in: Callable[[int, int], None] | None = None,
        styles: Mapping[str, Any] | None = None,
        player: PlayerWindow | None = None,
        count_in_keys: tuple[int, int] = (35, 42),
        on_part_on: Callable[[str, int, int], None] | None = None,
        on_part_off: Callable[[str, int], None] | None = None,
        trace: Callable[..., None] | None = None,
    ) -> None:
        """``styles`` adds style objects known only to this clock, looked up
        before the built-in ones. ``player`` is kept on the clock's beat grid.
        ``count_in_keys`` are the drum keys for downbeat and other beats.
        ``on_part_on(kind, pitch, velocity)`` and ``on_part_off(kind, pitch)`` take
        notes for any other instrument a style names; without them those play as drums.
        ``trace(kind, **data)`` hears what was planned, dropped and why; it must be quick."""
        self._trace = trace
        self._uids = itertools.count(1)
        self.sounding_uid = 0        # the planned note now being sent
        self._on_piano_on = on_piano_on
        self._on_piano_off = on_piano_off
        self._on_bass_on = on_bass_on
        self._on_bass_off = on_bass_off
        self._on_drum_on = on_drum_on
        self._on_drum_off = on_drum_off
        self._on_bar_start = on_bar_start
        self._on_chord_change = on_chord_change
        self._on_count_in = on_count_in
        self._styles = dict(styles or {})
        self._player = player
        self._count_in_keys = count_in_keys
        self._on_part_on, self._on_part_off = on_part_on, on_part_off
        self.stats = ClockStats()

        self._task: asyncio.Task | None = None
        self._stop_event: asyncio.Event = asyncio.Event()
        self._bpm: int = 120
        self._beats_per_bar: int = 4
        self._style: str = "swing"
        self._voicing: str = "rootless_a"
        # v2: bars is list-of-lists. Each entry is the chords for ONE source
        # bar (length 1-4). The simple single-chord-per-bar API is wrapped
        # into this shape at entry.
        self._bars: list[list[ParsedChord]] = []
        # Song form: prebuilt FormBar list (source_bar + section + flags).
        # When present this replaces the simple `bars[bar % len]` loop
        # and lets the clock walk repeats / endings / coda jumps.
        self._form_bars: list[FormBar] = []
        self._song_form: SongForm | None = None
        self._bar_idx: int = 0
        self._pending: _Pending = _Pending()
        # Every note now sounding: (kind, pitch) -> (note-off, its timer).
        self._sounding: dict[
            tuple[str, int], tuple[Callable[[int], None], asyncio.TimerHandle]
        ] = {}
        self._beat = 0.0            # beats played since start (seek-proof)
        self._max_bars: int | None = None
        self._written = -1          # newest bar the style has been asked for
        # Live transpose (semitones, -12..12). Piano + bass pitches are
        # shifted by this amount at dispatch time; chord display strings
        # broadcast on bar_start / chord_change are also transposed.
        self._transpose: int = 0
        # Per-instrument mute. Filters events at dispatch time so the
        # master loop still walks the form (the bar pulse, the keyboard
        # highlight, the WS broadcasts all keep firing).
        self._mute: _Mute = _Mute()
        # Count-in: when > 0, start() runs N silent bars of clicks first.
        self._count_in_bars: int = 0
    # ----- public state ----------------------------------------------------

    @property
    def is_playing(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def bpm(self) -> int:
        return self._bpm

    @property
    def style(self) -> str:
        return self._style

    @property
    def voicing(self) -> str:
        return self._voicing

    @property
    def beats_per_bar(self) -> int:
        return self._beats_per_bar

    @property
    def bar_idx(self) -> int:
        return self._bar_idx

    @property
    def transpose(self) -> int:
        return self._transpose

    @property
    def mute(self) -> dict[str, bool]:
        return {"drums": self._mute.drums, "bass": self._mute.bass, "piano": self._mute.piano}

    # ----- lifecycle -------------------------------------------------------

    async def start(
        self,
        chords: list[ParsedChord] | None = None,
        *,
        bars: list[list[ParsedChord]] | None = None,
        bpm: int = 120,
        beats_per_bar: int = 4,
        style: str = "swing",
        song_form: SongForm | None = None,
        voicing_style: str | None = None,
        transpose: int = 0,
        count_in_bars: int = 0,
        max_bars: int | None = None,
        start_bar: int = 0,
    ) -> None:
        """Begin playback. If already running, this restarts cleanly.

        Two chord-input shapes are accepted:

          - ``chords=[ParsedChord, ParsedChord, ...]`` (legacy): one chord
            per bar. We wrap each into a singleton bar internally.
          - ``bars=[[chord], [chord, chord], [chord, chord, chord], ...]``:
            v2 multi-chord-per-bar shape. Each inner list is one source
            bar; the clock subdivides the bar's beats so every chord plays.

        ``song_form`` (optional) replaces the simple ``bars`` cycle with a
        SongForm iterator that honors repeats / endings / coda / D.S./D.C.
        When the form is exhausted we loop it from the top, so the band keeps
        playing for as long as the user wants.

        ``voicing_style`` (optional) selects one of
        :data:`backend.engine.voicings.VOICING_STYLES`. When omitted we pick
        a style-appropriate default (e.g. drop-2 for ballads).

        ``max_bars`` (optional) ends playback after that many bars instead of
        looping forever. ``start_bar`` begins part of the way in.
        """
        await self.stop()
        new_bars: list[list[ParsedChord]] = []
        if bars is not None:
            for bar in bars:
                bar_list = [c for c in (bar or []) if c is not None]
                if bar_list:
                    new_bars.append(bar_list)
        elif chords:
            new_bars = [[c] for c in chords if c is not None]
        if not new_bars and song_form is None:
            return
        self._bars = new_bars
        self._song_form = song_form
        self._form_bars = list(song_form.iter_form()) if song_form is not None else []
        self._bpm = max(20, int(bpm))
        self._beats_per_bar = max(1, int(beats_per_bar))
        self._style = style or "swing"
        self._voicing = (voicing_style or default_voicing_for_style(self._style)).strip().lower()
        self._bar_idx = max(0, int(start_bar))
        self._pending = _Pending()
        self._transpose = max(-12, min(12, int(transpose or 0)))
        self._count_in_bars = max(0, min(2, int(count_in_bars or 0)))
        self._max_bars = max_bars
        self._written = -1
        self._beat = 0.0
        self.stats = ClockStats()
        if self._player is not None:
            self._player.reset()
        for extra in self._styles.values():
            if hasattr(extra, "reset"):
                extra.reset()
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._run(), name="master-clock")

    async def stop(self) -> None:
        """Cancel the loop and silence every channel."""
        if self._task is not None and not self._task.done():
            self._stop_event.set()
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
        self._task = None
        self._silence()

    async def wait(self) -> None:
        """Return when playback ends (``max_bars`` reached or :meth:`stop`)."""
        if self._task is not None:
            await asyncio.wait({self._task})
            if not self._task.cancelled() and (exc := self._task.exception()) is not None:
                log.error("the clock stopped on an error", exc_info=exc)

    # ----- live updates ----------------------------------------------------

    def set_bpm(self, new_bpm: int) -> None:
        """Queue a tempo change for the next bar boundary."""
        self._pending.bpm = max(20, int(new_bpm))

    def set_style(self, new_style: str) -> None:
        """Queue a style change for the next bar boundary."""
        self._pending.style = (new_style or "swing").strip().lower()

    def set_voicing_style(self, new_voicing: str) -> None:
        """Queue a voicing-style change for the next bar boundary."""
        from .voicings import VOICING_STYLES
        name = (new_voicing or "rootless_a").strip().lower()
        if name not in VOICING_STYLES:
            name = "rootless_a"
        self._pending.voicing = name

    def set_transpose(self, semitones: int) -> None:
        """Queue a transpose change (semitones, -12..12) for the next bar.

        The shift applies to every dispatched piano + bass pitch and to
        the chord display strings broadcast on `bar_start` / `chord_change`.
        Drums are unchanged (they're percussion, not pitched).
        """
        self._pending.transpose = max(-12, min(12, int(semitones)))

    def set_mute(
        self,
        *,
        drums: bool | None = None,
        bass: bool | None = None,
        piano: bool | None = None,
    ) -> None:
        """Update per-instrument mute. Takes effect immediately (filters at
        dispatch time); not deferred to a bar boundary."""
        if drums is not None:
            self._mute.drums = bool(drums)
        if bass is not None:
            self._mute.bass = bool(bass)
        if piano is not None:
            self._mute.piano = bool(piano)

    def set_meter(self, beats_per_bar: int) -> None:
        """Queue a new number of beats per bar for the next bar boundary."""
        self._pending.beats_per_bar = max(1, int(beats_per_bar))

    def set_max_bars(self, max_bars: int | None) -> None:
        """Change where playback ends; None plays until stopped."""
        self._max_bars = max_bars

    def seek(self, bar_idx: int) -> None:
        """Jump to the given 0-indexed source bar at the next bar boundary."""
        self._pending.next_bar_idx = max(0, int(bar_idx))

    def set_chords(
        self,
        chords: list[ParsedChord] | None = None,
        *,
        bars: list[list[ParsedChord]] | None = None,
        beats_per_bar: int | None = None,
        song_form: SongForm | None = None,
    ) -> None:
        """Replace the chord list (and optional SongForm) at the next bar
        boundary. Accepts either the legacy ``chords`` shape (one chord per
        bar) or the v2 ``bars`` shape (multi-chord per bar). Passing
        ``song_form=None`` reverts to the simple cyclic list."""
        new_bars: list[list[ParsedChord]] = []
        if bars is not None:
            new_bars = [
                [c for c in (bar or []) if c is not None]
                for bar in bars
            ]
            new_bars = [b for b in new_bars if b]
        elif chords is not None:
            new_bars = [[c] for c in chords if c is not None]
        self._pending.bars = new_bars
        self._pending.song_form = song_form
        if beats_per_bar is not None:
            self._pending.beats_per_bar = max(1, int(beats_per_bar))

    def set_song_form(self, form: SongForm) -> None:
        """Convenience: swap in a new SongForm using its measures as the
        chord cycle. Applied at the next bar boundary."""
        from ..analysis import changes as changes_mod
        new_bars: list[list[ParsedChord]] = []
        for fb in form.iter_form():
            bar: list[ParsedChord] = []
            for sym in (fb.bar_chords or [fb.chord]):
                pc = changes_mod.parse_chord_symbol(sym) if sym else None
                if pc is not None:
                    bar.append(pc)
            if bar:
                new_bars.append(bar)
        # We pass the form so the iterator overrides bars[] cycling.
        self.set_chords(bars=new_bars, song_form=form)

    # ----- main loop -------------------------------------------------------

    async def _run(self) -> None:
        loop = asyncio.get_running_loop()
        next_start: float | None = None      # where the grid puts the next barline
        ahead: _Ahead | None = None
        order = itertools.count()            # keeps heap entries comparable
        carried: list[tuple[float, int, StyleEvent | None]] = []    # added late, for the next bar
        try:
            # ----- Count-in (silent bars of clicks) -----------------------
            if self._count_in_bars > 0:
                next_start = await self._do_count_in(loop, self._count_in_bars)
                # Only ever play once per start().
                self._count_in_bars = 0
                # Write the first bar during the last click, so it starts on time.
                ahead = self._write_ahead(self._bar_idx, 0.0, next_start) or _Ahead((), [])
                # A pickup (negative offset) sounds before the downbeat.
                pickup = min((e.t_offset_ms for e in ahead.events), default=0)
                await self._wait_until(loop, next_start + min(0, pickup) / 1000.0)

            while not self._stop_event.is_set():
                self._apply_pending()
                if self._max_bars is not None and self._bar_idx >= self._max_bars:
                    return

                if not self._bars and not self._form_bars:
                    return

                bar_chords, _, form_bar = self._bar_chords_at(self._bar_idx)
                if not bar_chords:
                    # Skip empty source bars defensively.
                    self._bar_idx += 1
                    await asyncio.sleep(0)       # all empty: stay stoppable
                    continue

                bpb = max(1, int(self._beats_per_bar))
                spb = 60.0 / max(20, int(self._bpm))
                now = loop.time()
                if next_start is None or now - next_start > _MAX_BEHIND_S:
                    self.stats.restarts += next_start is not None
                    next_start = now
                bar_start, bar_end = next_start, next_start + bpb * spb
                next_start = bar_end
                self._set_player_grid(loop, bar_start, self._beat, spb)

                await self._announce_bar(bar_chords, form_bar, bpb)

                if self._trace is not None:
                    self._trace("bar", bar=self._bar_idx, spb=spb, meter=bpb, beat=self._beat, at=self._stamp(loop, bar_start))
                if ahead is not None and ahead.key == self._bar_key(self._bar_idx):
                    events = ahead.events + ahead.held_back
                else:
                    if ahead is not None:
                        self._take_back(ahead)
                    events = self._build_bar(self._bar_idx, self._beat, bar_start)
                    if ahead is not None:
                        events = self._reconcile(events, ahead.sounded)
                ahead = None
                stale: set[int] = set()      # those of a version that was taken back
                pickups: set[int] = set()    # queue numbers of the next bar's early notes

                # One time-ordered queue; None marks "write the next bar now".
                queue: list[tuple[float, int, StyleEvent | None]] = carried
                carried = []
                for ev in events:
                    at = bar_start + ev.t_offset_ms / 1000.0
                    # A note beyond the barline waits there; it must not hold the bar up.
                    (queue if at < bar_end else carried).append((at, next(order), ev))
                style = self._style_object()
                lead = getattr(style, "lookahead_beats", None)
                if lead:
                    queue.append((bar_end - float(lead) * spb, next(order), None))
                # A style may also look again at these points of every beat, and add notes.
                queue += [(bar_start + (b + check) * spb, next(order), _CHECK)
                          for check in getattr(style, "checkpoint_beats", ()) for b in range(bpb)]
                heapq.heapify(queue)

                while queue:
                    target, number, ev = heapq.heappop(queue)
                    await self._wait_until(loop, target)
                    if self._stop_event.is_set():
                        return
                    if ev is _CHECK:
                        added = self._ask(style.checkpoint, self._beat + (target - bar_start) / spb) or ()
                        for e in self._planned(added, target, self._bar_idx):
                            at = target + e.t_offset_ms / 1000.0
                            if at < bar_end:
                                heapq.heappush(queue, (at, next(order), e))
                            else:
                                carried.append((at, next(order), e))
                        continue
                    if ev is not None:
                        early = number in pickups or number in stale
                        if early and (number not in pickups or ahead.key != self._key_after(self._bar_idx + 1)):
                            if number in pickups:
                                ahead.held_back.append(ev)   # its bar is about to be written again
                            continue
                        if ev.channel_kind == "drums" and loop.time() - target > _TOO_LATE_S:
                            self.stats.skipped += 1
                            self._dropped(ev, "late")
                            continue             # after a stall, catch up without a burst
                        if hasattr(style, "shape"):
                            # The last word on a note is had just before it sounds.
                            shaped = self._ask(style.shape, ev, self._beat + (target - bar_start) / spb, default=ev)
                            if shaped is None:
                                self._dropped(ev, "shaped")
                                continue
                            ev = shaped
                        self.stats.late_ms.append((loop.time() - target) * 1000.0)
                        self._dispatch(ev)
                        if early:
                            ahead.sounded.append((ev, self._key_of(ev)))
                        # A change since the next bar was written: write it again as soon as
                        # there is a gap between notes, not at the barline.
                        gap = (queue[0][0] if queue else bar_end) - loop.time()
                        if ahead is None or gap < _REWRITE_S or ahead.key == self._key_after(self._bar_idx + 1):
                            continue
                    heard = ahead.sounded if ahead is not None else []
                    if ahead is not None:
                        ahead.held_back += [e for _, n, e in queue if n in pickups]
                        stale |= pickups
                        pickups.clear()
                        self._take_back(ahead)
                    ahead = self._write_ahead(self._bar_idx + 1, self._beat + bpb, bar_end)
                    if ahead is None:        # the tune ends here
                        if heard:
                            self._reconcile([], heard)
                        continue
                    if heard:
                        ahead.events = self._reconcile(ahead.events, heard, bar_end - loop.time())
                        ahead.sounded = heard
                    # Notes played a hair early belong before the barline.
                    for e in ahead.events:
                        if e.t_offset_ms < 0:
                            n = next(order)
                            pickups.add(n)
                            heapq.heappush(queue, (bar_end + e.t_offset_ms / 1000.0, n, e))
                    ahead.events = [e for e in ahead.events if e.t_offset_ms >= 0]

                await self._wait_until(loop, bar_end)
                self._bar_idx += 1
                self._beat += bpb
        except asyncio.CancelledError:
            return
        finally:
            self._silence()

    # ----- reacting at once --------------------------------------------------

    def play_now(self, events: Iterable[StyleEvent]) -> None:
        """Sound notes this instant (from the loop thread, while playing)."""
        if self.is_playing:
            loop = asyncio.get_running_loop()
            for ev in self._planned(events, loop.time(), self._bar_idx):
                self._dispatch(ev)

    def finish(self) -> None:
        """End as soon as is musical: the next bar not yet written is the last,
        and the style is told so. :meth:`stop` still ends at once."""
        last = self.next_unwritten + 1
        self._max_bars = min(self._max_bars or last, last)

    @property
    def next_unwritten(self) -> int:
        p = self._pending
        if p.next_bar_idx is not None:           # about to jump: what was written goes
            return p.next_bar_idx
        if p.bars is not None:
            return 0
        return max(self._bar_idx, self._written) + 1

    # ----- a bar ahead, and taking it back -----------------------------------

    def _after_changes(self, upcoming: int, do: Callable[[int], Any]) -> Any:
        """``do(bar)`` with the changes now waiting for the barline already made.
        ``bar`` is ``upcoming``, or wherever they lead instead."""
        p = self._pending
        if p == _Pending():
            return do(upcoming)
        was = {k: getattr(self, k) for k in ("_bpm", "_style", "_voicing", "_bars", "_song_form", "_form_bars", "_bar_idx", "_beats_per_bar", "_transpose")}
        self._pending, self._bar_idx = replace(p), upcoming
        try:
            self._apply_pending()
            return do(self._bar_idx)
        finally:
            self._pending = p
            for k, v in was.items():
                setattr(self, k, v)

    def _write_ahead(self, upcoming: int, start_beat: float, at: float) -> _Ahead | None:
        """The bar after this one, as it will be if nothing (more) changes; None if there is none."""
        def write(bar_idx: int) -> _Ahead | None:
            if self._max_bars is not None and bar_idx >= self._max_bars:
                return None
            save = getattr(self._style_object(), "save", None)
            undo = self._ask(save) if save is not None else None
            return _Ahead(self._bar_key(bar_idx), self._build_bar(bar_idx, start_beat, at), undo)
        return self._after_changes(upcoming, write)

    def _key_after(self, upcoming: int) -> tuple:
        return self._after_changes(upcoming, self._bar_key)

    def _take_back(self, ahead: _Ahead) -> None:
        """The bar written ahead will not be played: the style forgets having written it."""
        self.stats.rewritten += 1
        if ahead.undo is not None:
            self._ask(ahead.undo)
        for ev in ahead.events + ahead.held_back:
            self._dropped(ev, "cancelled")

    def _reconcile(self, events: list[StyleEvent], sounded: list[tuple[StyleEvent, int]], early: float = 0.0) -> list[StyleEvent]:
        """A pickup of the bar that was taken back may be ringing already. Where the
        new bar wants the same thing on its downbeat, the one we heard is it; where it
        wants something else, the old note makes way. ``early``: seconds left to the barline."""
        out, stand_in = list(events), []
        for old, key in sounded:
            layer = getattr(old, "layer", "")
            twin = next((e for e in out if e.t_offset_ms < _DOWNBEAT_MS and e.channel_kind == old.channel_kind
                         and (self._key_of(e) == key or layer == "swirl" == getattr(e, "layer", ""))), None)
            if twin is None:
                self._release(old.channel_kind, key)
                continue
            out.remove(twin)
            self._dropped(twin, "sounded already")
            self._ring_on(old.channel_kind, key, early + (twin.t_offset_ms + twin.duration_ms) / 1000.0)
            stand_in.append((old, key))
        sounded[:] = stand_in                    # should the bar change again, these count for it
        return out

    def _planned(self, events: Iterable[StyleEvent], start: float, bar_idx: int) -> list[StyleEvent]:
        """Number the notes and tell the recorder, if there is one."""
        if self._trace is None:
            return list(events)
        loop, out = asyncio.get_running_loop(), []
        for ev in events:
            ev = replace(ev, uid=next(self._uids))
            out.append(ev)
            self._trace("planned", id=ev.uid, slot=ev.channel_kind, pitch=ev.pitch, vel=ev.velocity, bar=bar_idx,
                        at=self._stamp(loop, start + ev.t_offset_ms / 1000.0), dur=ev.duration_ms / 1000.0, layer=getattr(ev, "layer", ""))
        return out

    def _dropped(self, ev: StyleEvent, why: str) -> None:
        if self._trace is not None:
            self._trace("dropped", id=ev.uid, why=why)

    @staticmethod
    def _stamp(loop: asyncio.AbstractEventLoop, at: float) -> float:
        """Loop time as the piano's notes are stamped."""
        return at + _perf(loop) - loop.time()

    # ----- helpers ---------------------------------------------------------

    def _ask(self, hook: Callable, *args: Any, default: Any = None) -> Any:
        try:
            return hook(*args)
        except Exception as exc:  # noqa: BLE001 - never let a reaction stop the time
            log.warning("style %r raised %s", self._style, exc)
            return default

    @staticmethod
    async def _wait_until(loop: asyncio.AbstractEventLoop, target: float) -> None:
        delay = target - loop.time()
        if delay > _SPIN_S:
            await asyncio.sleep(delay - _SPIN_S)
        while loop.time() < target:
            pass

    def _set_player_grid(
        self, loop: asyncio.AbstractEventLoop, at: float, beat: float, spb: float,
    ) -> None:
        if self._player is not None:
            # Note events are stamped with perf_counter; the grid is in loop time.
            self._player.set_grid(self._stamp(loop, at), beat, spb)

    def _style_object(self) -> Any:
        return self._styles.get(self._style) or get_style(self._style)

    def _bar_key(self, bar_idx: int) -> tuple:
        """What a written bar depends on; if this changed, it is written again."""
        return (bar_idx, self._style, self._bpm, self._beats_per_bar, self._voicing,
                id(self._bars), id(self._song_form), self._transpose,
                self._max_bars is not None and bar_idx - self._max_bars >= -1 and bar_idx - self._max_bars)

    async def _announce_bar(
        self, bar_chords: list[ParsedChord], form_bar: FormBar | None, bpb: int,
    ) -> None:
        """Send ``on_bar_start`` and one ``on_chord_change`` per chord."""
        beat = 0
        for i, (chord, beats) in enumerate(zip(bar_chords, _split_bar_beats(bpb, len(bar_chords)))):
            shown = transpose_chord(chord, self._transpose) if self._transpose else chord
            scale_root, scale_name, _alts = scale_for_chord(shown)
            try:
                if i == 0 and self._on_bar_start is not None:
                    result = self._on_bar_start(
                        self._bar_idx, shown, scale_root, scale_name, form_bar
                    )
                    if asyncio.iscoroutine(result):
                        await result
            except Exception as exc:  # noqa: BLE001
                log.debug("on_bar_start raised %s", exc)
            try:
                if self._on_chord_change is not None:
                    result = self._on_chord_change(
                        kind="chord_change",
                        bar=self._bar_idx,
                        beat_offset=float(beat),
                        chord=shown.display,
                        scale_root=scale_root,
                        scale_name=scale_name,
                        chord_index_in_bar=i,
                        chord_count_in_bar=len(bar_chords),
                        form_bar=form_bar,
                    )
                    if asyncio.iscoroutine(result):
                        await result
            except Exception as exc:  # noqa: BLE001
                log.debug("on_chord_change raised %s", exc)
            beat += beats

    def _build_bar(self, bar_idx: int, start_beat: float, at: float) -> list[StyleEvent]:
        """Ask the active style for one bar, offsets relative to its barline."""
        t0 = time.perf_counter()
        self._written = bar_idx
        bar_chords, next_bar_chords, _ = self._bar_chords_at(bar_idx)
        if not bar_chords:
            return []
        bpb = max(1, int(self._beats_per_bar))
        splits = _split_bar_beats(bpb, len(bar_chords))
        next_chord = next_bar_chords[0] if next_bar_chords else None
        style = self._style_object()
        events: list[StyleEvent] = []
        try:
            if hasattr(style, "bar_events"):
                n = len(self._form_bars) or len(self._bars)
                events = list(style.bar_events(BarContext(
                    bar_idx=bar_idx, chords=bar_chords, splits=splits,
                    next_chord=next_chord, beats_per_bar=bpb, bpm=self._bpm,
                    form_pos=bar_idx % n, start_beat=start_beat,
                    ahead=[(c, _split_bar_beats(bpb, len(c)))
                           for c in (self._bar_chords_at(bar_idx + k)[0] for k in (1, 2)) if c],
                    last=self._max_bars is not None and bar_idx == self._max_bars - 1,
                )))
            else:
                qms = 60_000.0 / max(20, int(self._bpm))
                beat = 0
                for i, (chord, beats) in enumerate(zip(bar_chords, splits)):
                    # Look ahead to the next chord, across the barline if need be.
                    following = bar_chords[i + 1] if i + 1 < len(bar_chords) else next_chord
                    offset = int(round(beat * qms))
                    for ev in style.events_for_bar(
                        bar_idx, chord, beats, self._bpm, following, self._voicing,
                        include_drums=(i == 0),
                    ):
                        events.append(StyleEvent(
                            t_offset_ms=ev.t_offset_ms + offset,
                            channel_kind=ev.channel_kind,
                            pitch=ev.pitch,
                            velocity=ev.velocity,
                            duration_ms=ev.duration_ms,
                        ))
                    beat += beats
        except Exception as exc:  # noqa: BLE001
            log.warning("style %r raised %s; bar %d is incomplete", self._style, exc, bar_idx)
        self.stats.build_ms.append((time.perf_counter() - t0) * 1000.0)
        return self._planned(events, at, bar_idx)

    async def _do_count_in(self, loop: asyncio.AbstractEventLoop, n_bars: int) -> float:
        """Play N silent bars of clicks before the form starts.

        - Bass drum (MIDI 35 unless ``count_in_keys`` says otherwise) on the downbeat of every count-in bar.
        - Closed hi-hat (MIDI 42, likewise) on every other beat.
        - WS subscribers get a `count_in` event per beat with the running
          beat number + total so the UI can show "1, 2, 3, 4..."
        - No piano comping; the form begins on the first downbeat after.

        Returns right after the last click, with the loop time of that downbeat.
        """
        bpb = max(1, int(self._beats_per_bar))
        qms = 60_000.0 / max(20, int(self._bpm)) / 1000.0  # seconds per beat
        total = n_bars * bpb
        beat_no = 0
        start_time = loop.time()
        # The player may already be warming up; the first bar can use that.
        self._set_player_grid(loop, start_time, -float(total), qms)
        low, high = self._count_in_keys
        for b in range(total):
            beat_no = b + 1
            await self._wait_until(loop, start_time + b * qms)
            # Click via drums channel (drums never mute / transpose).
            try:
                if b % bpb == 0:
                    # Downbeat: bass drum.
                    self._strike("drums", low, 100, qms * 0.4)
                else:
                    # Off-beat: closed hi-hat.
                    self._strike("drums", high, 80, qms * 0.25)
            except Exception as exc:  # noqa: BLE001
                log.debug("count_in click failed: %s", exc)
            if self._on_count_in is not None:
                try:
                    self._on_count_in(beat_no, total)
                except Exception as exc:  # noqa: BLE001
                    log.debug("on_count_in raised %s", exc)
        return start_time + total * qms

    def _strike(self, kind: str, pitch: int, velocity: int, seconds: float) -> None:
        """Start a note and book its note-off. A key still sounding is let go
        first, so an old note-off can never cut a new note short."""
        if kind == "piano":
            on, off = self._on_piano_on, self._on_piano_off
        elif kind == "bass":
            on, off = self._on_bass_on, self._on_bass_off
        elif kind == "drums":
            on, off = self._on_drum_on, self._on_drum_off
        else:
            on, off = partial(self._on_part_on, kind), partial(self._on_part_off, kind)
        self._release(kind, pitch)
        timer = asyncio.get_running_loop().call_later(
            max(0.0, seconds), self._release, kind, pitch
        )
        self._sounding[kind, pitch] = (off, timer)
        try:
            on(pitch, velocity)
        except Exception as exc:  # noqa: BLE001
            log.debug("note_on dispatch failed: %s", exc)

    def _release(self, kind: str, pitch: int) -> None:
        held = self._sounding.pop((kind, pitch), None)
        if held is None:
            return
        off, timer = held
        timer.cancel()
        try:
            off(pitch)
        except Exception as exc:  # noqa: BLE001
            log.debug("note_off dispatch failed: %s", exc)

    def _ring_on(self, kind: str, pitch: int, seconds: float) -> None:
        """Move the note-off of a sounding note."""
        held = self._sounding.get((kind, pitch))
        if held is not None:
            held[1].cancel()
            timer = asyncio.get_running_loop().call_later(max(0.0, seconds), self._release, kind, pitch)
            self._sounding[kind, pitch] = (held[0], timer)

    def _silence(self) -> None:
        """Send the note-off for everything still sounding, right now."""
        for kind, pitch in list(self._sounding):
            self._release(kind, pitch)

    def _apply_pending(self) -> None:
        if self._pending.bpm is not None:
            self._bpm = self._pending.bpm
            self._pending.bpm = None
        if self._pending.style is not None:
            new_style = self._pending.style
            # If the user only changed style (and not voicing), align the
            # voicing to the new style's recommended default. This keeps
            # ballad → drop_2 / funk → quartal magic working when the user
            # flips between styles live.
            if self._pending.voicing is None:
                self._voicing = default_voicing_for_style(new_style)
            self._style = new_style
            self._pending.style = None
        if self._pending.voicing is not None:
            self._voicing = self._pending.voicing
            self._pending.voicing = None
        if self._pending.bars is not None:
            self._bars = self._pending.bars
            self._song_form = self._pending.song_form
            self._form_bars = (
                list(self._song_form.iter_form())
                if self._song_form is not None else []
            )
            self._bar_idx = 0  # restart on new chord list
            self._pending.bars = None
            self._pending.song_form = None
        if self._pending.beats_per_bar is not None:
            self._beats_per_bar = self._pending.beats_per_bar
            self._pending.beats_per_bar = None
        if self._pending.transpose is not None:
            self._transpose = self._pending.transpose
            self._pending.transpose = None
        if self._pending.next_bar_idx is not None:
            self._bar_idx = self._pending.next_bar_idx
            self._pending.next_bar_idx = None

    def _bar_chords_at(
        self,
        bar_idx: int,
    ) -> tuple[list[ParsedChord], list[ParsedChord], FormBar | None]:
        """Look up (bar_chords, next_bar_chords, form_bar) for ``bar_idx``.

        When a SongForm is wired up we walk the precomputed FormBar list
        cyclically; otherwise fall back to the simple ``bars[]`` cycle.
        ``next_bar_chords`` lets the per-sub-bar logic look ahead across
        the bar boundary so the walking bass picks an approach tone to
        the FIRST chord of the next bar (not the last chord of this bar).
        """
        if self._form_bars:
            n = len(self._form_bars)
            idx = bar_idx % n
            fb = self._form_bars[idx]
            next_fb = self._form_bars[(idx + 1) % n]
            cur = self._parse_form_bar_chords(fb)
            nxt = self._parse_form_bar_chords(next_fb)
            return cur, nxt, fb
        if not self._bars:
            return [], [], None
        n = len(self._bars)
        cur = list(self._bars[bar_idx % n])
        nxt = list(self._bars[(bar_idx + 1) % n])
        return cur, nxt, None

    def _parse_form_bar_chords(self, fb: FormBar) -> list[ParsedChord]:
        """Resolve a FormBar's chord symbols into ParsedChord, falling back
        to the cached source-bar chord pool if parsing the symbol fails.
        """
        from ..analysis import changes as changes_mod
        out: list[ParsedChord] = []
        syms = list(fb.bar_chords) if fb.bar_chords else ([fb.chord] if fb.chord else [])
        for sym in syms:
            pc = changes_mod.parse_chord_symbol(sym) if sym else None
            if pc is not None:
                out.append(pc)
        if out:
            return out
        # Fallback: the source bar from the cached bars list.
        if self._bars:
            return list(self._bars[fb.source_bar % len(self._bars)])
        return []

    def _dispatch(self, ev: StyleEvent) -> None:
        try:
            self._play_event(ev)
        except Exception as exc:  # noqa: BLE001 - one bad note must not end the music
            log.warning("could not play %r: %s", ev, exc)

    def _play_event(self, ev: StyleEvent) -> None:
        kind = ev.channel_kind
        if kind not in ("piano", "bass", "drums") and self._on_part_on is None:
            kind = "drums"
        if getattr(self._mute, kind, False):
            self._dropped(ev, "muted")
            return
        self.sounding_uid = ev.uid
        self._strike(kind, self._key_of(ev), ev.velocity, ev.duration_ms / 1000.0)
        self.sounding_uid = 0

    def _key_of(self, ev: StyleEvent) -> int:
        # Percussion keys are instruments, not notes: never transpose them.
        fixed = ev.channel_kind in ("drums", "perc") or ev.channel_kind not in ("piano", "bass") and self._on_part_on is None
        return max(0, min(127, ev.pitch + (0 if fixed else self._transpose)))
