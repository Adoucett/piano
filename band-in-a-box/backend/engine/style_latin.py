"""Latin / salsa pattern with 3-2 son clave + tumbao bass + montuno comp.

Voices:

- **Piano**: montuno-style 8th-note comp, rootless voicing arpeggiated
  high-low-high-low across the bar.
- **Bass**: tumbao - root on beat 1, root on beat 2-and, 5th on beat 3,
  octave on beat 4-and (a classic Cuban tumbao).
- **Drums**: 3-2 son clave on woodblock; closed hi-hat (mimicking timbale
  cascara) on every eighth; congas on beats 2 and 4.
"""
from __future__ import annotations

from ..analysis.changes import ParsedChord
from .style_base import (
    DRUM_HIGH_CONGA,
    DRUM_LOW_CONGA,
    DRUM_HIHAT_CLOSED,
    DRUM_WOODBLOCK_HI,
    StyleEvent,
    bass_root_midi,
    beat_to_ms,
    ms_per_beat,
    voicing_for_bar,
)


# 3-2 son clave hit positions (in 4/4 beats)
_CLAVE_3_2 = [0.0, 1.5, 2.5, 4.0 + 1.0, 4.0 + 2.0]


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

    # ---- Piano: montuno (rootless arpeggio high-low) ----------------------
    voicing = voicing_for_bar(chord, bar_idx, voicing_style)
    if voicing:
        # eighth-note montuno: alternate top voicing notes vs bottom voicing
        top = voicing[-2:]
        bot = voicing[:2]
        pattern = [
            (0.0, top, 70),
            (0.5, top, 60),
            (1.0, bot, 64),
            (1.5, top, 64),
            (2.0, top, 68),
            (2.5, bot, 60),
            (3.0, top, 64),
            (3.5, bot, 58),
        ]
        for beat, notes, vel in pattern:
            t_ms = beat_to_ms(beat, bpm)
            for p in notes:
                out.append(StyleEvent(
                    t_offset_ms=t_ms,
                    channel_kind="piano",
                    pitch=p,
                    velocity=vel,
                    duration_ms=int(round(qms * 0.4)),
                ))

    # ---- Bass: tumbao (root on 1, root on 2-and, 5th on 3, octave on 4-and) -
    root = bass_root_midi(chord, octave_base=36)
    if root is not None:
        five = root + 7
        octv = root + 12
        bass_hits = [
            (0.0,  root, 80),
            (1.5,  root, 72),
            (2.0,  five, 76),
            (3.5,  octv, 70),
        ]
        bdur = int(round(qms * 0.6))
        for beat, pitch, vel in bass_hits:
            out.append(StyleEvent(
                t_offset_ms=beat_to_ms(beat, bpm),
                channel_kind="bass",
                pitch=pitch,
                velocity=vel,
                duration_ms=bdur,
            ))

    # ---- Drums: 3-2 son clave (over 2-bar cycle) + cascara + congas -------
    # Skip percussion on sub-bars after the first: the master clock emits
    # ``include_drums=False`` so the clave / cascara / congas pattern lines
    # up with the bar boundary, not every chord change.
    if not include_drums:
        return sorted(out, key=lambda e: e.t_offset_ms)
    sdur = int(round(qms * 0.25))

    # Pick the half of the 2-bar clave we're on this bar
    half = 0 if (bar_idx % 2 == 0) else 1
    clave_hits_this_bar = [b - 4.0 if b >= 4.0 else b
                           for b in _CLAVE_3_2
                           if (b < 4.0) == (half == 0)]
    for beat in clave_hits_this_bar:
        out.append(StyleEvent(
            t_offset_ms=beat_to_ms(beat, bpm),
            channel_kind="drums",
            pitch=DRUM_WOODBLOCK_HI,
            velocity=82,
            duration_ms=sdur,
        ))

    # cascara (closed hi-hat as a stand-in) - eighth notes
    for beat in range(bpb):
        for sub in (0.0, 0.5):
            out.append(StyleEvent(
                t_offset_ms=beat_to_ms(beat + sub, bpm),
                channel_kind="drums",
                pitch=DRUM_HIHAT_CLOSED,
                velocity=52 if sub == 0.0 else 42,
                duration_ms=sdur,
            ))

    # congas on 2 and 4 (low + high)
    for beat in (1, 3):
        out.append(StyleEvent(
            t_offset_ms=beat_to_ms(beat, bpm),
            channel_kind="drums",
            pitch=DRUM_LOW_CONGA if beat == 1 else DRUM_HIGH_CONGA,
            velocity=72,
            duration_ms=sdur,
        ))

    return sorted(out, key=lambda e: e.t_offset_ms)
