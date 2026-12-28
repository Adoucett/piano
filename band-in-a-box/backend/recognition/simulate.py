"""Synthetic jazz pianist for benchmarking tune recognition.

Generates realistic MIDI ``(t_seconds, midi_bytes)`` streams from a song dict,
completely independent of ``recognition.chords`` likelihood templates:
- Uses ``backend.analysis.changes.parse_chord_symbol`` and
  ``backend.engine.harmony.harmony_of`` to build rootless, shell, and spread voicings.
- Adds comping rhythms with swing and anticipations, right-hand melody lines
  with chromatic passing notes, arpeggios/rolled chords, sustain pedal,
  dropped chords, wrong notes, harmonic substitutions (tritone sub, ii-V
  insertion, passing diminished), and tempo 60-260 BPM with gradual drift.

Also provides out-of-catalogue negative generators: random diatonic/functional
progressions, free playing/noodling/scales, and a loader for The Vigilante take.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from ..analysis.changes import parse_chord_symbol
from ..bandbox.songs import in_key
from ..engine.harmony import Harmony, harmony_of, plain_symbol


@dataclass(frozen=True)
class Difficulty:
    name: str
    rootless_prob: float
    melody_prob: float
    chromatic_prob: float
    arpeggio_prob: float
    pedal_prob: float
    drop_chord_prob: float
    wrong_note_prob: float
    sub_prob: float          # tritone sub / ii-V / passing dim
    anticipation_prob: float
    tempo_drift_pct: float   # max cumulative tempo drift over the excerpt


DIFFICULTIES: dict[str, Difficulty] = {
    "clean": Difficulty(
        name="clean",
        rootless_prob=0.25,
        melody_prob=0.25,
        chromatic_prob=0.05,
        arpeggio_prob=0.15,
        pedal_prob=0.4,
        drop_chord_prob=0.0,
        wrong_note_prob=0.0,
        sub_prob=0.0,
        anticipation_prob=0.15,
        tempo_drift_pct=0.02,
    ),
    "normal": Difficulty(
        name="normal",
        rootless_prob=0.55,
        melody_prob=0.65,
        chromatic_prob=0.18,
        arpeggio_prob=0.25,
        pedal_prob=0.6,
        drop_chord_prob=0.06,
        wrong_note_prob=0.03,
        sub_prob=0.08,
        anticipation_prob=0.35,
        tempo_drift_pct=0.05,
    ),
    "hard": Difficulty(
        name="hard",
        rootless_prob=0.75,
        melody_prob=0.85,
        chromatic_prob=0.30,
        arpeggio_prob=0.35,
        pedal_prob=0.75,
        drop_chord_prob=0.14,
        wrong_note_prob=0.07,
        sub_prob=0.18,
        anticipation_prob=0.45,
        tempo_drift_pct=0.10,
    ),
}


def _voicing_for(h: Harmony, rng: random.Random, rootless: bool) -> list[int]:
    """Build a jazz piano voicing (MIDI pitches) from ``Harmony``."""
    r = h.root
    third = (r + h.third) % 12 if h.third is not None else (r + 4) % 12
    seventh = (r + h.seventh) % 12 if h.seventh is not None else (r + 9) % 12
    fifth = h.fifth
    ninth = (r + (h.tensions[0] if h.tensions else 2)) % 12

    if rootless:
        # Bill Evans A (3-5-7-9) or B (7-9-3-5) rootless voicing around C3-E4
        if rng.random() < 0.5:
            pcs = [third, fifth, seventh, ninth]
        else:
            pcs = [seventh, ninth, third, fifth]
        base = rng.choice((48, 52))
    else:
        style = rng.choice(("shell", "spread"))
        if style == "shell":
            pcs = [h.bass, third, seventh]
            base = rng.choice((42, 46))
        else:
            pcs = [h.bass, seventh, third, ninth]
            base = rng.choice((40, 44))

    notes: list[int] = []
    cur = base
    for p in pcs:
        # Place pitch class p at or above cur
        cand = cur + ((p - cur) % 12)
        if cand > 74:
            cand -= 12
        notes.append(cand)
        cur = cand + 1
    return sorted(set(notes))


def _substitute_harmony(h: Harmony, rng: random.Random) -> Harmony:
    """Apply a realistic jazz substitution (tritone sub on dominant, or passing dim)."""
    if h.dominant and rng.random() < 0.7:
        # Tritone substitution: dominant a tritone away shares 3rd and 7th
        new_r = (h.root + 6) % 12
        return Harmony(
            bass=new_r,
            root=new_r,
            fifth=(new_r + 7) % 12,
            tones=frozenset({new_r, (new_r + 4) % 12, (new_r + 7) % 12, (new_r + 10) % 12}),
            scale=frozenset((new_r + x) % 12 for x in (0, 2, 4, 6, 7, 9, 10)),
            dominant=True,
            slash=False,
            third=4,
            seventh=10,
            tensions=(),
        )
    # Passing diminished a half-step below
    new_r = (h.root - 1) % 12
    return Harmony(
        bass=new_r,
        root=new_r,
        fifth=(new_r + 6) % 12,
        tones=frozenset({new_r, (new_r + 3) % 12, (new_r + 6) % 12, (new_r + 9) % 12}),
        scale=frozenset((new_r + x) % 12 for x in (0, 2, 3, 5, 6, 8, 9, 11)),
        dominant=False,
        slash=False,
        third=3,
        seventh=9,
        tensions=(),
    )


def simulate_song(
    song: dict,
    *,
    seed: int = 0,
    difficulty: str = "normal",
    start_bar: int = 0,
    shift: int = 0,
    bpm: float | None = None,
    n_bars: int = 16,
) -> tuple[list[tuple[float, bytes]], list[tuple[float, int, float, int]]]:
    """Simulate a jazz pianist playing ``n_bars`` of ``song`` starting at ``start_bar``.

    Returns ``(midi_events, bar_lines)`` where:
    - ``midi_events`` is a time-sorted list of ``(t_seconds, midi_bytes)``
    - ``bar_lines`` is a list of ``(t_bar, true_bar_idx, spb, meter)``
    """
    rng = random.Random(seed)
    diff = DIFFICULTIES[difficulty]
    _, moved_bars = in_key(song, shift)
    total_bars = len(moved_bars)
    intro = min(int(song.get("intro") or 0), max(0, total_bars - 1))
    meter = int(song.get("meter") or 4)
    base_bpm = float(bpm if bpm is not None else rng.uniform(75.0, 220.0))
    base_bpm = max(60.0, min(260.0, base_bpm))
    drift_dir = rng.choice((-1.0, 1.0))

    raw_events: list[tuple[float, int, bytes]] = []  # (t, order, midi_bytes)
    bar_lines: list[tuple[float, int, float, int]] = []

    t = 0.0
    cur_bar = start_bar % total_bars
    pedal_down = False
    melody_pitch = rng.randint(67, 79)

    for step in range(n_bars):
        # Gradual tempo drift
        frac = step / max(1, n_bars)
        cur_bpm = base_bpm * (1.0 + drift_dir * diff.tempo_drift_pct * frac)
        spb = 60.0 / max(55.0, min(270.0, cur_bpm))
        bar_dur = meter * spb
        bar_lines.append((t, cur_bar, spb, meter))

        symbols = moved_bars[cur_bar].split()
        harmonies: list[Harmony] = []
        for sym in symbols:
            p = parse_chord_symbol(plain_symbol(sym))
            if p is not None:
                harmonies.append(harmony_of(p))
        if not harmonies:
            harmonies = [harmony_of(parse_chord_symbol("Cmaj7"))]

        slot_dur = bar_dur / len(harmonies)
        for ci, h in enumerate(harmonies):
            slot_t = t + ci * slot_dur
            if rng.random() < diff.drop_chord_prob:
                continue

            h_play = _substitute_harmony(h, rng) if rng.random() < diff.sub_prob else h
            rootless = rng.random() < diff.rootless_prob
            voicing = _voicing_for(h_play, rng, rootless=rootless)

            # Wrong note perturbation
            if rng.random() < diff.wrong_note_prob and voicing:
                idx = rng.randrange(len(voicing))
                voicing[idx] = max(36, min(84, voicing[idx] + rng.choice((-1, 1))))

            # Anticipation: push chord onset by up to half a beat
            ant = -rng.uniform(0.3, 0.5) * spb if (step > 0 or ci > 0) and rng.random() < diff.anticipation_prob else 0.0
            onset = max(0.0, slot_t + ant + rng.gauss(0.0, 0.012))

            # Sustain pedal changes near chord onset
            if rng.random() < diff.pedal_prob:
                if pedal_down:
                    raw_events.append((max(0.0, onset - 0.02), 0, bytes([0xB0, 64, 0])))
                raw_events.append((onset + 0.02, 2, bytes([0xB0, 64, 127])))
                pedal_down = True
            elif pedal_down and rng.random() < 0.5:
                raw_events.append((max(0.0, onset - 0.02), 0, bytes([0xB0, 64, 0])))
                pedal_down = False

            # Strike voicing (rolled/arpeggiated or block)
            dur = slot_dur * rng.uniform(0.55, 0.92)
            is_arp = rng.random() < diff.arpeggio_prob
            for ni, pitch in enumerate(voicing):
                dt = ni * rng.uniform(0.025, 0.065) if is_arp else ni * rng.uniform(0.0, 0.012)
                vel = max(30, min(118, int(rng.gauss(78, 12))))
                t_on = onset + dt
                t_off = t_on + max(0.12, dur - dt)
                raw_events.append((t_on, 1, bytes([0x90, pitch, vel])))
                raw_events.append((t_off, 0, bytes([0x80, pitch, 0])))

            # Optional second comping hit inside a full-bar chord
            if len(harmonies) == 1 and rng.random() < 0.45:
                hit_t = slot_t + rng.choice((1.5, 2.0, 2.5)) * spb
                if hit_t < t + bar_dur - 0.15:
                    for pitch in voicing:
                        vel = max(25, min(110, int(rng.gauss(68, 12))))
                        raw_events.append((hit_t, 1, bytes([0x90, pitch, vel])))
                        raw_events.append((hit_t + rng.uniform(0.15, 0.4) * spb, 0, bytes([0x80, pitch, 0])))

            # Right-hand melody line (scale + chromatic passing notes)
            if rng.random() < diff.melody_prob:
                scale_pcs = sorted(h_play.scale)
                n_mel = rng.randint(2, max(2, int(slot_dur / (0.45 * spb))))
                for mi in range(n_mel):
                    mt = slot_t + (mi + rng.uniform(0.0, 0.35)) * (slot_dur / n_mel)
                    if rng.random() < diff.chromatic_prob:
                        melody_pitch += rng.choice((-1, 1))
                    else:
                        # Pick a scale note near melody_pitch
                        cands = [p for p in range(62, 86) if (p % 12) in scale_pcs and abs(p - melody_pitch) <= 5]
                        if cands:
                            melody_pitch = rng.choice(cands)
                    melody_pitch = max(62, min(86, melody_pitch))
                    vel = max(40, min(120, int(rng.gauss(84, 10))))
                    mdur = rng.uniform(0.25, 0.7) * (slot_dur / n_mel)
                    raw_events.append((mt, 1, bytes([0x90, melody_pitch, vel])))
                    raw_events.append((mt + max(0.08, mdur), 0, bytes([0x80, melody_pitch, 0])))

        t += bar_dur
        cur_bar += 1
        if cur_bar >= total_bars:
            cur_bar = intro

    if pedal_down:
        raw_events.append((t, 0, bytes([0xB0, 64, 0])))

    raw_events.sort(key=lambda x: (x[0], x[1]))
    return [(ts, data) for ts, _, data in raw_events], bar_lines


def simulate_random_progression(seed: int, n_bars: int = 16, difficulty: str = "normal") -> list[tuple[float, bytes]]:
    """Negative set (b): random diatonic/functional jazz progression not from the songbook."""
    rng = random.Random(seed)
    roots = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
    quals = ("maj7", "m7", "7", "m7b5", "dim7", "6", "7b9")
    bars: list[str] = []
    cur = rng.randrange(12)
    for _ in range(n_bars):
        # Mix circle-of-fifths, half-step, and random diatonic jumps
        step = rng.choice((5, 7, 2, 10, 1, 11, 3, 4, 8, 9))
        cur = (cur + step) % 12
        q = rng.choice(quals)
        bars.append(roots[cur] + q)
    fake_song = {"id": "rand", "title": "Random", "key": "C", "minor": False, "meter": 4, "bars": bars, "intro": 0}
    events, _ = simulate_song(fake_song, seed=seed + 10000, difficulty=difficulty, n_bars=n_bars)
    return events


def simulate_free_noodling(seed: int, duration_s: float = 24.0) -> list[tuple[float, bytes]]:
    """Negative set (c): free playing, scales, chromatic runs, and noodling."""
    rng = random.Random(seed)
    raw: list[tuple[float, int, bytes]] = []
    t = 0.0
    pitch = rng.randint(55, 72)
    mode = rng.choice(("scale", "chromatic", "clusters"))
    scale = [0, 2, 4, 5, 7, 9, 11] if rng.random() < 0.5 else [0, 2, 3, 5, 7, 8, 10]
    root = rng.randrange(12)
    while t < duration_s:
        dt = rng.uniform(0.12, 0.35)
        if mode == "scale":
            step = rng.choice((-2, -1, 1, 2))
            cands = [p for p in range(45, 85) if ((p - root) % 12) in scale]
            idx = min(range(len(cands)), key=lambda i: abs(cands[i] - pitch))
            pitch = cands[max(0, min(len(cands) - 1, idx + step))]
            notes = [pitch]
        elif mode == "chromatic":
            pitch = max(45, min(85, pitch + rng.choice((-1, 1, 2, -2))))
            notes = [pitch]
        else:
            # Random non-functional clusters
            p0 = rng.randint(48, 72)
            notes = [p0, p0 + rng.choice((1, 2, 6)), p0 + rng.choice((5, 7, 11))]
        vel = rng.randint(55, 105)
        for p in notes:
            raw.append((t, 1, bytes([0x90, p, vel])))
            raw.append((t + dt * 0.85, 0, bytes([0x80, p, 0])))
        t += dt
    raw.sort(key=lambda x: (x[0], x[1]))
    return [(ts, data) for ts, _, data in raw]


def take_to_midi_events(sim_notes: list[tuple[float, float, int, int]], bpm: float = 140.0) -> list[tuple[float, bytes]]:
    """Convert ``load_take`` ``(beat_on, beat_off, pitch, vel)`` into ``(t_seconds, midi_bytes)``."""
    spb = 60.0 / bpm
    raw: list[tuple[float, int, bytes]] = []
    for on_b, off_b, pitch, vel in sim_notes:
        raw.append((on_b * spb, 1, bytes([0x90, int(pitch), max(1, min(127, int(vel)))])))
        raw.append((off_b * spb, 0, bytes([0x80, int(pitch), 0])))
    raw.sort(key=lambda x: (x[0], x[1]))
    return [(ts, data) for ts, _, data in raw]
