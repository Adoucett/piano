"""Song-form iterator: walks measures + sections into a playback sequence.

The :class:`SongForm` class converts the flat ``measures`` list plus the
:class:`SectionMark` list emitted by :func:`parse_irealpro_sections` into
an iterator that walks the song the way a player would: through repeats,
through 1st / 2nd endings, jumping on D.S./D.C. al Coda / al Fine.

The output is a stream of :class:`FormBar` records, each carrying both the
**global** bar index (the playback position - what the master clock counts)
and the **source** bar index (the index into ``measures`` - what the chord
chart highlights). Repeats produce multiple FormBars sharing the same
``source_bar`` but different ``bar_global_idx``.

Coverage: open/close repeats with ``<Nx>`` count overrides, 1st/2nd/3rd
endings, D.S./D.C. al Coda, D.S./D.C. al Fine, D.S./D.C. al 2nd/3rd ending.
A safety cap (``MAX_FORM_BARS``) prevents infinite loops in edge cases.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterator, Optional

from .sections import SectionMark


MAX_FORM_BARS = 4096


@dataclass
class FormBar:
    """One playback bar emitted by :meth:`SongForm.iter_form`."""

    bar_global_idx: int
    source_bar: int
    chord: str                                 # first chord (downbeat) - legacy
    bar_chords: list[str] = field(default_factory=list)  # full chord list 1-4
    section_label: Optional[str] = None
    is_first_ending: bool = False
    is_second_ending: bool = False
    is_coda: bool = False
    is_fine: bool = False
    ending: Optional[str] = None


class SongForm:
    """Walk ``measures`` through the form encoded by ``sections``.

    ``measures`` may be either:
      - ``list[str]``       — one chord per bar (legacy)
      - ``list[list[str]]`` — list of chord lists per bar (v2; multi-chord
        bars carry every chord through the form)

    Both shapes are normalized internally to ``list[list[str]]`` so callers
    that need the legacy view can still read ``FormBar.chord`` (the bar's
    first / downbeat chord) while new code uses ``FormBar.bar_chords``.
    """

    def __init__(
        self,
        measures: list[str] | list[list[str]],
        sections: list[SectionMark] | None = None,
    ) -> None:
        normalized: list[list[str]] = []
        for m in measures or []:
            if isinstance(m, list):
                bar = [str(c) for c in m if c]
                normalized.append(bar)
            elif isinstance(m, str):
                normalized.append([m] if m else [])
            else:
                normalized.append([])
        self.measures: list[list[str]] = normalized
        # `_measures_first` keeps the legacy single-chord-per-bar shape for
        # any callers that still rely on it.
        self._measures_first: list[str] = [
            (bar[0] if bar else "") for bar in normalized
        ]
        self.sections = list(sections or [])
        self._build()

    # ----- precompute per-bar attribute tables ----------------------------

    def _build(self) -> None:
        self.section_letters: dict[int, str] = {}
        self.endings: dict[int, str] = {}
        self.open_repeats: set[int] = set()
        self.close_repeats: dict[int, int] = {}  # bar -> repeat count
        self.coda_bars: list[int] = []
        self.fine_bar: Optional[int] = None
        self.segno_bar: Optional[int] = None
        # Per-bar jump marker, kind in {'dc_coda','dc_fine','ds_coda',
        # 'ds_fine','dc_nth','ds_nth'}; for *_nth we also stash the n.
        self.jumps: dict[int, dict] = {}

        for sm in self.sections:
            if sm.kind == "rehearsal_letter":
                # First-write wins so a repeat reprise of the same letter
                # doesn't overwrite the earlier bar's label.
                self.section_letters.setdefault(sm.bar, sm.value)
            elif sm.kind == "ending":
                self.endings[sm.bar] = sm.value
            elif sm.kind == "open_repeat":
                self.open_repeats.add(sm.bar)
            elif sm.kind == "close_repeat":
                self.close_repeats[sm.bar] = max(2, int(sm.repeats))
            elif sm.kind == "coda":
                self.coda_bars.append(sm.bar)
            elif sm.kind == "segno":
                if self.segno_bar is None:
                    self.segno_bar = sm.bar
            elif sm.kind == "staff_text":
                self._record_staff_text(sm.bar, sm.value)

    def _record_staff_text(self, bar: int, text: str) -> None:
        t = (text or "").strip().lower()
        if not t:
            return
        if t == "fine":
            if self.fine_bar is None:
                self.fine_bar = bar
            return
        # D.C. / D.S. variants - record at this bar so that AFTER playing
        # this bar, we jump.
        m = re.search(r"al\s+(\d+)\s*(?:st|nd|rd|th)?\s*(?:end|ending)?", t)
        nth = int(m.group(1)) if m else None
        if "d.c." in t and "fine" in t:
            self.jumps[bar] = {"kind": "dc_fine"}
        elif "d.c." in t and "coda" in t:
            self.jumps[bar] = {"kind": "dc_coda"}
        elif "d.c." in t and nth is not None:
            self.jumps[bar] = {"kind": "dc_nth", "n": nth}
        elif "d.s." in t and "fine" in t:
            self.jumps[bar] = {"kind": "ds_fine"}
        elif "d.s." in t and "coda" in t:
            self.jumps[bar] = {"kind": "ds_coda"}
        elif "d.s." in t and nth is not None:
            self.jumps[bar] = {"kind": "ds_nth", "n": nth}
        elif "d.c." in t:
            self.jumps[bar] = {"kind": "dc"}
        elif "d.s." in t:
            self.jumps[bar] = {"kind": "ds"}

    # ----- iteration -------------------------------------------------------

    def iter_form(self) -> Iterator[FormBar]:
        """Yield :class:`FormBar` records for the entire song form."""
        n = len(self.measures)
        if n == 0:
            return

        bar = 0
        global_idx = 0

        # Repeat stack: each entry is [start_bar, passes_done, target_count]
        repeat_stack: list[list[int]] = []
        # When set, the very next time we encounter a coda mark (Q) we
        # leap to the *next* coda mark elsewhere in the song.
        coda_jump_pending = False
        # When set, stop at the first bar carrying the Fine marker.
        fine_pending = False
        # When set, force the next encountered ending region to take the
        # ending whose value == forced_ending_n (skip earlier endings).
        forced_ending_n: Optional[int] = None
        # Has the special D.C./D.S. jump already fired? (don't re-fire).
        jump_consumed_at: set[int] = set()

        while bar < n and global_idx < MAX_FORM_BARS:
            # 1) Open repeat at this bar - push if new.
            if bar in self.open_repeats:
                if not repeat_stack or repeat_stack[-1][0] != bar:
                    target_count = self._lookup_repeat_count_for_open(bar)
                    repeat_stack.append([bar, 0, target_count])

            # 2) Ending - if this bar starts an ending and the ending number
            #    doesn't match the current pass, skip past this ending block.
            ending_val = self.endings.get(bar)
            if ending_val is not None:
                desired = self._desired_ending_pass(repeat_stack, forced_ending_n)
                if int(ending_val) != desired:
                    next_bar = self._skip_to_matching_ending(bar, desired)
                    if next_bar is None or next_bar >= n:
                        return
                    bar = next_bar
                    continue
                # Once we've actually entered the forced ending, clear the
                # forced flag so subsequent repeats behave normally.
                if forced_ending_n is not None and int(ending_val) == forced_ending_n:
                    forced_ending_n = None

            # 3) Coda jump - if pending and this bar has a Q, leap to next Q.
            if coda_jump_pending and bar in self.coda_bars:
                later = [b for b in self.coda_bars if b > bar]
                coda_jump_pending = False
                if later:
                    bar = later[0]
                    continue
                # No outbound coda found - just play through.

            # 4) Yield the FormBar.
            bar_chords = list(self.measures[bar]) if 0 <= bar < n else []
            chord = bar_chords[0] if bar_chords else ""
            yield FormBar(
                bar_global_idx=global_idx,
                source_bar=bar,
                chord=chord,
                bar_chords=bar_chords,
                section_label=self.section_letters.get(bar),
                is_first_ending=(self.endings.get(bar) == "1"),
                is_second_ending=(self.endings.get(bar) == "2"),
                is_coda=(bar in self.coda_bars),
                is_fine=(bar == self.fine_bar),
                ending=self.endings.get(bar),
            )
            global_idx += 1

            # 5) Stop at Fine if pending.
            if fine_pending and bar == self.fine_bar:
                return

            # 6) Close-repeat: do we loop?
            if bar in self.close_repeats and repeat_stack:
                top = repeat_stack[-1]
                top[1] += 1  # one more pass done
                target = top[2]
                if top[1] < target:
                    bar = top[0]
                    continue
                # Otherwise fall through and pop after we leave this bar.
                repeat_stack.pop()

            # 7) D.C. / D.S. jumps - fire AFTER playing this bar.
            jmp = self.jumps.get(bar)
            if jmp and bar not in jump_consumed_at:
                jump_consumed_at.add(bar)
                kind = jmp["kind"]
                if kind == "dc_coda":
                    bar = 0
                    coda_jump_pending = True
                    repeat_stack = []
                    continue
                if kind == "dc_fine":
                    bar = 0
                    fine_pending = True
                    repeat_stack = []
                    continue
                if kind == "ds_coda":
                    bar = self.segno_bar if self.segno_bar is not None else 0
                    coda_jump_pending = True
                    repeat_stack = []
                    continue
                if kind == "ds_fine":
                    bar = self.segno_bar if self.segno_bar is not None else 0
                    fine_pending = True
                    repeat_stack = []
                    continue
                if kind == "dc_nth":
                    bar = 0
                    forced_ending_n = jmp.get("n")
                    repeat_stack = []
                    continue
                if kind == "ds_nth":
                    bar = self.segno_bar if self.segno_bar is not None else 0
                    forced_ending_n = jmp.get("n")
                    repeat_stack = []
                    continue
                # Plain "dc" / "ds" without coda/fine/Nth - jump back to
                # top/segno and play through to the end exactly once.
                if kind == "dc":
                    bar = 0
                    repeat_stack = []
                    continue
                if kind == "ds":
                    bar = self.segno_bar if self.segno_bar is not None else 0
                    repeat_stack = []
                    continue

            # 8) Default: advance.
            bar += 1

    # ----- helpers ---------------------------------------------------------

    def _lookup_repeat_count_for_open(self, open_bar: int) -> int:
        """Find the matching close_repeat count for an open at ``open_bar``."""
        # Find the first close_repeat whose bar > open_bar.
        candidates = [(b, c) for b, c in self.close_repeats.items() if b >= open_bar]
        if not candidates:
            return 2
        candidates.sort()
        return candidates[0][1]

    def _desired_ending_pass(
        self,
        repeat_stack: list[list[int]],
        forced_n: Optional[int],
    ) -> int:
        """Return the ending number we want at the current pass."""
        if forced_n is not None:
            return forced_n
        if repeat_stack:
            return repeat_stack[-1][1] + 1
        return 1

    def _skip_to_matching_ending(self, from_bar: int, desired: int) -> Optional[int]:
        """Find the next bar at-or-after ``from_bar`` whose ending value
        matches ``desired``. Returns ``None`` if none is found before the
        end of the song."""
        n = len(self.measures)
        # First look forward for an explicit matching ending mark.
        for b in range(from_bar + 1, n):
            ev = self.endings.get(b)
            if ev is not None and int(ev) == desired:
                return b
        # No matching ending - return None to signal "end of form reached".
        return None

    # ----- public lookahead -----------------------------------------------

    def lookahead(self, n_steps: int = 1) -> Optional[str]:
        """Return the chord ``n_steps`` bars ahead of the current iteration
        point, walking the form correctly. Used by walking-bass approach-tone
        selection.

        Stateless: this is a one-shot helper that re-iterates from the top.
        Callers that need fast lookahead should keep their own iterator and
        peek ahead in their own state. For master-clock use, we expose a
        simpler 'next chord after the current source bar' API instead.
        """
        if n_steps <= 0:
            return self._measures_first[0] if self._measures_first else None
        out = list(self.iter_form())
        if not out:
            return None
        target = min(n_steps, len(out) - 1)
        return out[target].chord
