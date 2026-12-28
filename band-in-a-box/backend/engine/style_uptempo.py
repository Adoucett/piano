"""Up-tempo swing pattern (faster than swing, denser comp + ride).

Voices:

- **Piano**: Charleston comp at *double* the rate of mid swing - hits on
  beats 1, the &-of-1, beat 3, and the &-of-3 (with swing eighths).
- **Bass**: walking quarter-notes with more chromatic motion - same
  building blocks as ``style_swing`` but with chromatic neighbors on the
  middle beats.
- **Drums**: ride on every beat AND every "and" (constant eighth-note
  pulse), hi-hat closed on 2 and 4.
"""
from __future__ import annotations

from ..analysis.changes import ParsedChord
from .style_base import (
    DRUM_HIHAT_CLOSED,
    DRUM_RIDE,
    StyleEvent,
    bass_root_midi,
    beat_to_ms,
    chord_tones_midi,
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

    # ---- Piano: dense Charleston (1, &-1, 3, &-3) -------------------------
    voicing = voicing_for_bar(chord, bar_idx, voicing_style)
    if voicing:
        comp_hits = [0.0, 0.5, 2.0, 2.5]
        for hit in comp_hits:
            t_ms = swing_eighth_ms(hit, bpm)
            for p in voicing:
                out.append(StyleEvent(
                    t_offset_ms=t_ms,
                    channel_kind="piano",
                    pitch=p,
                    velocity=66 if hit in (0.0, 2.0) else 56,
                    duration_ms=int(round(qms * 0.4)),
                ))

    # ---- Bass: walking quarters with chromatic neighbors ------------------
    line = walking_bass_line(chord, next_chord, beats_per_bar=bpb, octave_base=36)
    # Replace beat-3 with a chromatic neighbor of beat-2's pitch (going up)
    # for extra forward motion.
    if len(line) >= 4:
        line = list(line)
        line[2] = line[1] + 1 if line[1] + 1 <= 60 else line[1] - 1
    for i, pitch in enumerate(line):
        out.append(StyleEvent(
            t_offset_ms=beat_to_ms(i, bpm),
            channel_kind="bass",
            pitch=pitch,
            velocity=82 if i == 0 else 74,
            duration_ms=int(round(qms * 0.92)),
        ))

    # ---- Drums: ride on every 8th, hihat closed on 2 + 4 ------------------
    # When the master clock splits a multi-chord bar into sub-bars it sets
    # ``include_drums=False`` for every sub-bar after the first so the
    # ride/hihat pattern fires once per source bar.
    if not include_drums:
        return sorted(out, key=lambda e: e.t_offset_ms)
    ride_dur = int(round(qms * 0.3))
    for beat in range(bpb):
        out.append(StyleEvent(
            t_offset_ms=beat_to_ms(beat, bpm),
            channel_kind="drums",
            pitch=DRUM_RIDE,
            velocity=70 if beat in (0, 2) else 60,
            duration_ms=ride_dur,
        ))
        out.append(StyleEvent(
            t_offset_ms=swing_eighth_ms(beat + 0.5, bpm),
            channel_kind="drums",
            pitch=DRUM_RIDE,
            velocity=58,
            duration_ms=ride_dur,
        ))
        if beat in (1, 3):
            out.append(StyleEvent(
                t_offset_ms=beat_to_ms(beat, bpm),
                channel_kind="drums",
                pitch=DRUM_HIHAT_CLOSED,
                velocity=80,
                duration_ms=ride_dur,
            ))

    return sorted(out, key=lambda e: e.t_offset_ms)


# keep import linters happy on helpers we ship for future enrichment
_ = (bass_root_midi, chord_tones_midi)
