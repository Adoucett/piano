"""Medium swing pattern.

Voices:

- **Piano**: rootless 4-note voicing, "Charleston" comp - hits on beat 1
  and the *and* of beat 2 (with swing eighth feel).
- **Bass**: walking quarter-notes, root-3rd-5th-approach with a chromatic
  approach to the next bar's root.
- **Drums**: ride cymbal on 1, the-and-of-2, 3, the-and-of-4 (the classic
  spang-a-lang with swing eighths); hi-hat closed on 2 and 4.

When the master clock subdivides a source bar into sub-bars (multi-chord
bars like ``Em7b5 | A7b9`` packed into one chart bar), it calls this
module once per sub-chord with the sub-bar's ``beats_per_bar`` and passes
``include_drums=True`` for the first sub-bar and ``False`` for the rest.
That keeps the bar-level drum pattern intact while the piano + bass
follow the chord changes within the bar.
"""
from __future__ import annotations

from ..analysis.changes import ParsedChord
from .style_base import (
    DRUM_HIHAT_CLOSED,
    DRUM_RIDE,
    StyleEvent,
    beat_to_ms,
    ms_per_beat,
    swing_eighth_ms,
    voicing_for_bar,
    walking_bass_line,
)


def events_for_bar(
    bar_idx: int,
    chord: ParsedChord,
    beats_per_bar: int = 4,
    bpm: int = 120,
    next_chord: ParsedChord | None = None,
    voicing_style: str = "rootless_a",
    *,
    include_drums: bool = True,
) -> list[StyleEvent]:
    out: list[StyleEvent] = []
    bpb = max(1, int(beats_per_bar))
    qms = ms_per_beat(bpm)

    # ---- Piano: Charleston comp (beat 1 + and-of-2) -----------------------
    voicing = voicing_for_bar(chord, bar_idx, voicing_style)
    if voicing:
        comp_hits = [0.0, 1.5]  # beat 1, and-of-2 (swung)
        for hit in comp_hits:
            t_ms = swing_eighth_ms(hit, bpm)
            for p in voicing:
                out.append(StyleEvent(
                    t_offset_ms=t_ms,
                    channel_kind="piano",
                    pitch=p,
                    velocity=70 if hit == 0.0 else 62,
                    duration_ms=int(round(qms * 0.6)),
                ))

    # ---- Bass: walking quarter-notes --------------------------------------
    line = walking_bass_line(chord, next_chord, beats_per_bar=bpb, octave_base=36)
    for i, pitch in enumerate(line):
        out.append(StyleEvent(
            t_offset_ms=beat_to_ms(i, bpm),
            channel_kind="bass",
            pitch=pitch,
            velocity=78 if i == 0 else 72,
            duration_ms=int(round(qms * 0.92)),
        ))

    # ---- Drums: ride spang-a-lang + hi-hat 2 & 4 --------------------------
    # `include_drums=False` is passed for every sub-bar after the first in
    # a multi-chord bar, so the bar-level drum pattern only fires once.
    if not include_drums:
        return sorted(out, key=lambda e: e.t_offset_ms)
    ride_dur = int(round(qms * 0.4))
    for beat in range(bpb):
        out.append(StyleEvent(
            t_offset_ms=beat_to_ms(beat, bpm),
            channel_kind="drums",
            pitch=DRUM_RIDE,
            velocity=70 if beat in (0, 2) else 60,
            duration_ms=ride_dur,
        ))
        # the "and" of beat 2 and beat 4 (swung)
        if beat in (1, 3):
            out.append(StyleEvent(
                t_offset_ms=swing_eighth_ms(beat + 0.5, bpm),
                channel_kind="drums",
                pitch=DRUM_RIDE,
                velocity=58,
                duration_ms=ride_dur,
            ))
        # hi-hat closed on 2 and 4
        if beat in (1, 3):
            out.append(StyleEvent(
                t_offset_ms=beat_to_ms(beat, bpm),
                channel_kind="drums",
                pitch=DRUM_HIHAT_CLOSED,
                velocity=80,
                duration_ms=ride_dur,
            ))

    return sorted(out, key=lambda e: e.t_offset_ms)
