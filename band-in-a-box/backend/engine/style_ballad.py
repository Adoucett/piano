"""Ballad pattern (slow, soft).

Voices:

- **Piano**: rootless voicing held for a whole bar, soft attack.
- **Bass**: half-notes - root on beat 1, fifth on beat 3.
- **Drums**: brushes feel - very soft snare on 2 and 4 (using the snare
  for a brush-tap impression; high-quality SF2s map separate brush
  patches).
"""
from __future__ import annotations

from ..analysis.changes import ParsedChord
from .style_base import (
    DRUM_SNARE,
    StyleEvent,
    bass_root_midi,
    beat_to_ms,
    ms_per_beat,
    voicing_for_bar,
)


def events_for_bar(
    bar_idx: int,
    chord: ParsedChord,
    beats_per_bar: int = 4,
    bpm: int = 120,
    next_chord: ParsedChord | None = None,
    voicing_style: str = "drop_2",
    *,
    include_drums: bool = True,
) -> list[StyleEvent]:
    out: list[StyleEvent] = []
    bpb = max(1, int(beats_per_bar))
    qms = ms_per_beat(bpm)

    # ---- Piano: whole-note voicing (full bar) -----------------------------
    voicing = voicing_for_bar(chord, bar_idx, voicing_style)
    if voicing:
        whole_dur = int(round(qms * bpb * 0.95))
        for p in voicing:
            out.append(StyleEvent(
                t_offset_ms=0,
                channel_kind="piano",
                pitch=p,
                velocity=44,
                duration_ms=whole_dur,
            ))

    # ---- Bass: half-notes (root on 1, fifth on 3) -------------------------
    root = bass_root_midi(chord, octave_base=36)
    if root is not None:
        five = root + 7
        half_dur = int(round(qms * 1.9))
        out.append(StyleEvent(0, "bass", root, 62, half_dur))
        if bpb >= 3:
            out.append(StyleEvent(
                t_offset_ms=beat_to_ms(2, bpm),
                channel_kind="bass",
                pitch=five,
                velocity=58,
                duration_ms=half_dur,
            ))

    # ---- Drums: very soft snare brush on 2 and 4 --------------------------
    # Skip drums on sub-bars after the first in a multi-chord bar — the
    # master clock signals this with ``include_drums=False`` so the brush
    # pattern stays bar-level rather than retriggering per chord.
    if not include_drums:
        return sorted(out, key=lambda e: e.t_offset_ms)
    sdur = int(round(qms * 0.4))
    for beat in (1, 3):
        if beat < bpb:
            out.append(StyleEvent(
                t_offset_ms=beat_to_ms(beat, bpm),
                channel_kind="drums",
                pitch=DRUM_SNARE,
                velocity=32,
                duration_ms=sdur,
            ))

    return sorted(out, key=lambda e: e.t_offset_ms)
