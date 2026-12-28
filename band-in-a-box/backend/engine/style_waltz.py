"""Jazz waltz (3/4) pattern.

Voices:

- **Piano**: rootless voicing on beat 1 only, soft sustain.
- **Bass**: root on beat 1, fifth on beat 3.
- **Drums**: ride cymbal on 1+2+3 (the classic jazz-waltz ride pattern),
  hi-hat closed on 2 and 3.
"""
from __future__ import annotations

from ..analysis.changes import ParsedChord
from .style_base import (
    DRUM_HIHAT_CLOSED,
    DRUM_RIDE,
    StyleEvent,
    bass_root_midi,
    beat_to_ms,
    ms_per_beat,
    voicing_for_bar,
)


def events_for_bar(
    bar_idx: int,
    chord: ParsedChord,
    beats_per_bar: int = 3,
    bpm: int = 120,
    next_chord: ParsedChord | None = None,
    voicing_style: str = "rootless_a",
    *,
    include_drums: bool = True,
) -> list[StyleEvent]:
    out: list[StyleEvent] = []
    # Default to 3 unless caller forces something else (some waltzes are 6/8;
    # keep the requested beats_per_bar so tempo math lines up).
    bpb = max(1, int(beats_per_bar))
    qms = ms_per_beat(bpm)

    # ---- Piano: chord on beat 1 -------------------------------------------
    voicing = voicing_for_bar(chord, bar_idx, voicing_style)
    if voicing:
        chord_dur = int(round(qms * (bpb - 0.1)))
        for p in voicing:
            out.append(StyleEvent(
                t_offset_ms=0,
                channel_kind="piano",
                pitch=p,
                velocity=58,
                duration_ms=chord_dur,
            ))

    # ---- Bass: 1 + 3 ------------------------------------------------------
    root = bass_root_midi(chord, octave_base=36)
    if root is not None:
        five = root + 7
        bdur = int(round(qms * 1.9))
        out.append(StyleEvent(0, "bass", root, 76, bdur))
        if bpb >= 3:
            out.append(StyleEvent(
                t_offset_ms=beat_to_ms(2, bpm),
                channel_kind="bass",
                pitch=five,
                velocity=70,
                duration_ms=bdur,
            ))

    # ---- Drums: ride on 1, 2, 3; hihat closed on 2 and 3 ------------------
    # ``include_drums=False`` from the master clock means we're on a
    # sub-bar of a multi-chord bar; the bar-level pattern was already
    # emitted by the first sub-bar's call.
    if not include_drums:
        return sorted(out, key=lambda e: e.t_offset_ms)
    ride_dur = int(round(qms * 0.4))
    for beat in range(bpb):
        out.append(StyleEvent(
            t_offset_ms=beat_to_ms(beat, bpm),
            channel_kind="drums",
            pitch=DRUM_RIDE,
            velocity=70 if beat == 0 else 56,
            duration_ms=ride_dur,
        ))
        if beat in (1, 2):
            out.append(StyleEvent(
                t_offset_ms=beat_to_ms(beat, bpm),
                channel_kind="drums",
                pitch=DRUM_HIHAT_CLOSED,
                velocity=64,
                duration_ms=ride_dur,
            ))

    return sorted(out, key=lambda e: e.t_offset_ms)
