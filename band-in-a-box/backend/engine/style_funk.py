"""Funk pattern.

Voices:

- **Piano**: Rhodes-style chord stabs on the 16th-note offbeats (the "e"
  and "a" of each beat), short and snappy.
- **Bass**: 16th-note bass with octave jumps - a syncopated funk groove
  derived from the chord root.
- **Drums**: kick on 1 + ghost; snare on 2 and 4; closed hi-hat on every
  16th; an open hi-hat on the and-of-4.
"""
from __future__ import annotations

from ..analysis.changes import ParsedChord
from .style_base import (
    DRUM_HIHAT_CLOSED,
    DRUM_HIHAT_OPEN,
    DRUM_KICK,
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
    voicing_style: str = "quartal",
    *,
    include_drums: bool = True,
) -> list[StyleEvent]:
    out: list[StyleEvent] = []
    bpb = max(1, int(beats_per_bar))
    qms = ms_per_beat(bpm)

    # ---- Piano: Rhodes stabs on the 16th-note "e" and "a" of every beat ---
    voicing = voicing_for_bar(chord, bar_idx, voicing_style)
    if voicing:
        stab_dur = int(round(qms * 0.18))
        for beat in range(bpb):
            for sub_beat in (0.25, 0.75):  # the "e" and "a"
                t_ms = beat_to_ms(beat + sub_beat, bpm)
                for p in voicing:
                    out.append(StyleEvent(
                        t_offset_ms=t_ms,
                        channel_kind="piano",
                        pitch=p,
                        velocity=64 if sub_beat == 0.25 else 56,
                        duration_ms=stab_dur,
                    ))

    # ---- Bass: 16th-note funk with octave pops ----------------------------
    root = bass_root_midi(chord, octave_base=36)
    if root is not None:
        octv = root + 12
        # Classic funk grid: 1 (root), e-1 rest, &-1 (root), a-1 (octave),
        # 2 (root), &-2 (octave), 3 (root), e-3 rest, a-3 (octave), 4 (root),
        # &-4 (root)
        bass_hits = [
            (0.00, root, 90, 0.20),
            (0.50, root, 78, 0.20),
            (0.75, octv, 82, 0.20),
            (1.00, root, 86, 0.20),
            (1.50, octv, 78, 0.20),
            (2.00, root, 88, 0.20),
            (2.75, octv, 78, 0.20),
            (3.00, root, 84, 0.20),
            (3.50, root, 76, 0.20),
        ]
        for beat, pitch, vel, dur_q in bass_hits:
            out.append(StyleEvent(
                t_offset_ms=beat_to_ms(beat, bpm),
                channel_kind="bass",
                pitch=pitch,
                velocity=vel,
                duration_ms=int(round(qms * dur_q)),
            ))

    # ---- Drums: 16th hi-hat + kick + snare 2/4 + ghost notes --------------
    # The master clock emits ``include_drums=False`` for every sub-bar
    # after the first in a multi-chord bar so the funk groove anchors on
    # the bar boundary instead of restarting at every chord change.
    if not include_drums:
        return sorted(out, key=lambda e: e.t_offset_ms)
    sdur = int(round(qms * 0.2))
    for beat in range(bpb):
        for sub in (0.0, 0.25, 0.5, 0.75):
            vel = 70 if sub == 0.0 else 50 if sub == 0.5 else 38
            pitch = (
                DRUM_HIHAT_OPEN if (beat == bpb - 1 and sub == 0.5)
                else DRUM_HIHAT_CLOSED
            )
            out.append(StyleEvent(
                t_offset_ms=beat_to_ms(beat + sub, bpm),
                channel_kind="drums",
                pitch=pitch,
                velocity=vel,
                duration_ms=sdur,
            ))

    # kick on 1, ghost-kick on the &-of-3
    out.append(StyleEvent(0, "drums", DRUM_KICK, 100, sdur))
    out.append(StyleEvent(beat_to_ms(2.5, bpm), "drums", DRUM_KICK, 60, sdur))

    # snare on 2 and 4, with ghost on the e-of-2 and a-of-3
    out.append(StyleEvent(beat_to_ms(1, bpm), "drums", DRUM_SNARE, 95, sdur))
    out.append(StyleEvent(beat_to_ms(3, bpm), "drums", DRUM_SNARE, 95, sdur))
    out.append(StyleEvent(beat_to_ms(1.25, bpm), "drums", DRUM_SNARE, 36, sdur))
    out.append(StyleEvent(beat_to_ms(2.75, bpm), "drums", DRUM_SNARE, 38, sdur))

    return sorted(out, key=lambda e: e.t_offset_ms)
