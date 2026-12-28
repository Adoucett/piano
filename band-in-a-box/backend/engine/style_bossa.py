"""Bossa Nova pattern.

Voices:

- **Piano**: bossa clave-style comp - rootless voicing on beat 1, the
  and-of-2, the and-of-3, and beat 4 (the classic 3-2 partido alto).
- **Bass**: bossa "root - 5th" pattern: root on 1, fifth (octave below or
  above the root for variation) on the and-of-2, root on 3, fifth on
  the-and-of-4.
- **Drums**: side-stick on 2 and 4 (rim click), soft kick on 1 and the
  and-of-3 (the "samba foot"). Closed hi-hat on every eighth.
"""
from __future__ import annotations

from ..analysis import scales as scales_mod
from ..analysis.changes import ParsedChord
from .style_base import (
    DRUM_HIHAT_CLOSED,
    DRUM_KICK,
    DRUM_SIDE_STICK,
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
    voicing_style: str = "rootless_a",
    *,
    include_drums: bool = True,
) -> list[StyleEvent]:
    out: list[StyleEvent] = []
    bpb = max(1, int(beats_per_bar))
    qms = ms_per_beat(bpm)

    # Bossa pattern is canonically a 4/4 idiom; if a non-4/4 chart slips
    # through, just stretch the hits proportionally (no reshuffling).
    scale = bpb / 4.0

    # ---- Piano: bossa clave comp ------------------------------------------
    voicing = voicing_for_bar(chord, bar_idx, voicing_style)
    comp_hits = [0.0, 1.5, 2.5, 3.0]   # 1, &-of-2, &-of-3, 4 (3-2 partido alto)
    if voicing:
        for hit in comp_hits:
            t_ms = beat_to_ms(hit * scale, bpm)
            for p in voicing:
                out.append(StyleEvent(
                    t_offset_ms=t_ms,
                    channel_kind="piano",
                    pitch=p,
                    velocity=64 if hit == 0.0 else 56,
                    duration_ms=int(round(qms * 0.6 * scale)),
                ))

    # ---- Bass: root-5 alternation -----------------------------------------
    root = bass_root_midi(chord, octave_base=36)
    if root is not None:
        # 5th = root + 7 semitones; alternate octaves for the "octave bossa"
        five = root + 7
        bass_hits: list[tuple[float, int]] = [
            (0.0, root),       # beat 1: root
            (1.5, five),       # &-of-2: 5th
            (2.0, root),       # beat 3: root
            (3.5, five - 12),  # &-of-4: 5th below
        ]
        # Last note becomes a chromatic approach to the *next* bar's root if
        # we know what's next - this is a bossa convention too.
        if next_chord is not None:
            nxt = bass_root_midi(next_chord, octave_base=36)
            if nxt is not None:
                approach = nxt - 1 if nxt - 1 >= 28 else nxt + 1
                bass_hits[-1] = (3.5, approach)

        bdur = int(round(qms * 0.85 * scale))
        for beat, pitch in bass_hits:
            out.append(StyleEvent(
                t_offset_ms=beat_to_ms(beat * scale, bpm),
                channel_kind="bass",
                pitch=pitch,
                velocity=74,
                duration_ms=bdur,
            ))

    # ---- Drums: side-stick clave + soft kick + 8th-note hihat -------------
    # ``include_drums=False`` from the master clock means we're a sub-bar
    # of a multi-chord bar; the percussion fires once at the bar's first
    # sub-chord and not again for the rest of the bar.
    if not include_drums:
        return sorted(out, key=lambda e: e.t_offset_ms)
    sdur = int(round(qms * 0.3))
    for beat in range(bpb):
        # closed hi-hat on every eighth
        for sub in (0.0, 0.5):
            out.append(StyleEvent(
                t_offset_ms=beat_to_ms(beat + sub, bpm),
                channel_kind="drums",
                pitch=DRUM_HIHAT_CLOSED,
                velocity=52 if sub == 0.0 else 44,
                duration_ms=sdur,
            ))
    # 4/4-positioned "feel" hits, scaled to the bar
    for hit, pitch, vel in [
        (0.0,  DRUM_KICK, 80),
        (1.0,  DRUM_SIDE_STICK, 78),
        (2.5,  DRUM_KICK, 74),
        (3.0,  DRUM_SIDE_STICK, 78),
    ]:
        out.append(StyleEvent(
            t_offset_ms=beat_to_ms(hit * scale, bpm),
            channel_kind="drums",
            pitch=pitch,
            velocity=vel,
            duration_ms=sdur,
        ))

    return sorted(out, key=lambda e: e.t_offset_ms)


# silence "unused import" warnings in the smoke linter without removing
# the import (we keep it because future refinements use scales_mod).
_ = scales_mod
