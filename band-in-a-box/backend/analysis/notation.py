"""Convert NoteEvent lists <-> ChatMIDI JSON and ABC notation.

The ChatMIDI format is a layered JSON packet:

    {
      "meta": {tempo_bpm, time_signature, key_guess, duration_bars, captured_freeform},
      "abc": "<ABC notation string>",
      "chords": [{bar, beat, symbol, voicing, dur_q, dyn}, ...],
      "melody": [{bar, beat, p, d_q, v}, ...],
      "sustain": [{t_ms, on}, ...],            # CC 64 events (sustain pedal)
      "raw_events": [{t_ms, p, on, v}, ...]
    }

Encoding is fully deterministic. Decoding accepts ChatMIDI JSON OR a bare
ABC string and yields a list of PlayEvent objects ready for the playback
scheduler (note_on, note_off, sustain).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Iterable

from ..core.event import NoteEvent, Session
from ..playback.scheduler import PlayEvent
from . import chord_detector, key_detector


_PITCH_NAMES_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_PITCH_NAMES_MIXED = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

# Velocity-to-dynamic mapping (rough but standard)
_DYNAMICS = [
    (0, "ppp"),
    (24, "pp"),
    (40, "p"),
    (54, "mp"),
    (68, "mf"),
    (84, "f"),
    (100, "ff"),
    (118, "fff"),
]

_DYNAMIC_TO_VEL = {label: vel for vel, label in _DYNAMICS}


def midi_to_name(pitch: int, mixed: bool = True) -> str:
    octave = (pitch // 12) - 1
    table = _PITCH_NAMES_MIXED if mixed else _PITCH_NAMES_SHARP
    return f"{table[pitch % 12]}{octave}"


def name_to_midi(name: str) -> int | None:
    """Parse 'C4', 'Eb3', 'F#5' -> MIDI number; tolerant of unicode flats/sharps."""
    if not name:
        return None
    name = name.strip().replace("\u266d", "b").replace("\u266f", "#")
    if len(name) < 2:
        return None
    letter = name[0].upper()
    if letter not in "CDEFGAB":
        return None
    base = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[letter]
    i = 1
    while i < len(name) and name[i] in "#b":
        if name[i] == "#":
            base += 1
        else:
            base -= 1
        i += 1
    try:
        octave = int(name[i:])
    except ValueError:
        return None
    return (octave + 1) * 12 + base


def velocity_to_dynamic(v: int) -> str:
    label = "mp"
    for threshold, lbl in _DYNAMICS:
        if v >= threshold:
            label = lbl
    return label


def dynamic_to_velocity(label: str) -> int:
    return _DYNAMIC_TO_VEL.get(label, 72)


@dataclass
class _QuantizedNote:
    pitch: int
    velocity: int
    start_q: float   # quarter notes from session start
    dur_q: float
    bar: int
    beat: float


def _quantize_session(
    session: Session,
    grid: str = "1/16",
) -> tuple[list[_QuantizedNote], float, int]:
    """Quantize a session's note events to the supplied grid.

    Returns (quantized_notes, beats_per_bar, total_bars).
    """
    bpm = max(20.0, session.bpm)
    ms_per_q = 60_000.0 / bpm
    denom = int(grid.split("/")[1]) if "/" in grid else 16
    q_per_unit = 4.0 / denom

    qnotes: list[_QuantizedNote] = []
    beats_per_bar = float(session.time_signature[0])

    for ev in session.notes:
        if ev.t_off_ms is None:
            continue
        start_q = (ev.t_on_ms / ms_per_q)
        dur_q = max(q_per_unit, (ev.duration_ms / ms_per_q))
        # Snap to grid
        start_q = round(start_q / q_per_unit) * q_per_unit
        dur_q = max(q_per_unit, round(dur_q / q_per_unit) * q_per_unit)
        bar = int(start_q // beats_per_bar) + 1
        beat = (start_q % beats_per_bar) + 1.0
        qnotes.append(_QuantizedNote(
            pitch=ev.pitch, velocity=ev.velocity,
            start_q=start_q, dur_q=dur_q, bar=bar, beat=beat,
        ))

    qnotes.sort(key=lambda n: (n.start_q, n.pitch))
    if qnotes:
        last_end_q = max(n.start_q + n.dur_q for n in qnotes)
        total_bars = max(1, int(-(-last_end_q // beats_per_bar)))  # ceil
    else:
        total_bars = 0
    return qnotes, beats_per_bar, total_bars


def _group_by_onset(qnotes: list[_QuantizedNote]) -> list[list[_QuantizedNote]]:
    groups: dict[float, list[_QuantizedNote]] = {}
    for n in qnotes:
        groups.setdefault(round(n.start_q, 4), []).append(n)
    return [groups[k] for k in sorted(groups.keys())]


def _key_guess(session: Session) -> str | None:
    bpm = max(20.0, session.bpm)
    ms_per_q = 60_000.0 / bpm
    pairs: list[tuple[int, float]] = []
    for ev in session.notes:
        if ev.t_off_ms is None:
            continue
        dur_q = ev.duration_ms / ms_per_q
        pairs.append((ev.pitch, dur_q))
    return key_detector.detect_key(pairs)


def _emit_chords_and_melody(
    qnotes: list[_QuantizedNote],
    beats_per_bar: float,
    min_chord_notes: int = 3,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """For each onset group:
        - if >= `min_chord_notes` simultaneous notes -> chord entry
        - the highest note of each group -> melody entry

    A "chord" is anything with at least `min_chord_notes` *distinct* pitches
    starting in the same quantization slot. 2-note overlaps are skipped, which
    eliminates the artifact entries produced when adjacent passage notes have
    a few ms of tail-overlap.
    """
    chords: list[dict[str, Any]] = []
    melody: list[dict[str, Any]] = []
    groups = _group_by_onset(qnotes)
    last_chord_symbol: str | None = None
    for group in groups:
        pitches = sorted({n.pitch for n in group})
        if len(pitches) >= min_chord_notes:
            symbol, _bass = chord_detector.detect_chord(pitches)
            dur_q = max(n.dur_q for n in group)
            avg_v = sum(n.velocity for n in group) / len(group)
            # Squash consecutive repeats of the same chord (common when a
            # voicing is restruck on every beat - the LLM doesn't need 8
            # copies of Cm7 in a row, but we keep the first as the marker).
            if symbol != last_chord_symbol:
                chords.append({
                    "bar": group[0].bar,
                    "beat": round(group[0].beat, 3),
                    "symbol": symbol or "?",
                    "voicing": [midi_to_name(p) for p in pitches],
                    "dur_q": round(dur_q, 3),
                    "dyn": velocity_to_dynamic(int(avg_v)),
                })
                last_chord_symbol = symbol
        # Melody = highest note of every onset group
        top = max(group, key=lambda n: n.pitch)
        melody.append({
            "bar": top.bar,
            "beat": round(top.beat, 3),
            "p": midi_to_name(top.pitch),
            "d_q": round(top.dur_q, 3),
            "v": velocity_to_dynamic(top.velocity),
        })
    return chords, melody


def _build_abc(
    qnotes: list[_QuantizedNote],
    beats_per_bar: float,
    bpm: float,
    time_signature: tuple[int, int],
    key_label: str | None,
    grid: str,
) -> str:
    """Render quantized notes as ABC notation."""
    denom = int(grid.split("/")[1]) if "/" in grid else 16
    q_per_unit = 4.0 / denom
    units_per_bar = int(round(beats_per_bar / q_per_unit))

    header = [
        "X:1",
        "T:Capture",
        f"M:{time_signature[0]}/{time_signature[1]}",
        f"L:1/{denom}",
        f"Q:1/4={int(round(bpm))}",
        f"K:{_abc_key(key_label)}",
    ]

    if not qnotes:
        return "\n".join(header) + "\nz" * units_per_bar + " |"

    groups = _group_by_onset(qnotes)
    total_units = int(round(max(n.start_q + n.dur_q for n in qnotes) / q_per_unit))
    total_units = max(total_units, units_per_bar)
    # round up to bar boundary
    if total_units % units_per_bar != 0:
        total_units += units_per_bar - (total_units % units_per_bar)

    tokens: list[str] = []
    cursor_units = 0
    sharp_key = _key_uses_sharps(key_label)
    gi = 0
    while cursor_units < total_units:
        if gi < len(groups):
            group = groups[gi]
            group_start_units = int(round(group[0].start_q / q_per_unit))
        else:
            group = None
            group_start_units = total_units

        if cursor_units < group_start_units:
            gap = group_start_units - cursor_units
            tokens.extend(_emit_rests(gap, units_per_bar, cursor_units))
            cursor_units = group_start_units
            continue

        if group is None:
            break

        group_dur_units = max(1, int(round(min(n.dur_q for n in group) / q_per_unit)))
        # Don't let a single note straddle a bar in ABC - clip and re-emit with ties.
        bar_remaining = units_per_bar - (cursor_units % units_per_bar)
        this_dur = min(group_dur_units, bar_remaining)

        token = _emit_note_group(group, this_dur, sharp_key)
        tokens.append(token)
        cursor_units += this_dur

        if this_dur < group_dur_units:
            # Tie across the barline.
            remaining = group_dur_units - this_dur
            tokens.append("|")
            while remaining > 0:
                step = min(remaining, units_per_bar)
                tokens[-1] = tokens[-1].rstrip()  # keep clean
                tokens.append("-" + _emit_note_group(group, step, sharp_key))
                cursor_units += step
                remaining -= step
                if remaining > 0:
                    tokens.append("|")
        # Insert barlines as we cross boundaries
        if cursor_units % units_per_bar == 0:
            tokens.append("|")
        gi += 1

    body = " ".join(tokens).rstrip()
    if not body.endswith("|"):
        body += " |"
    return "\n".join(header) + "\n" + body


def _emit_rests(gap_units: int, units_per_bar: int, cursor_units: int) -> list[str]:
    out: list[str] = []
    remaining = gap_units
    pos = cursor_units
    while remaining > 0:
        bar_remaining = units_per_bar - (pos % units_per_bar)
        step = min(remaining, bar_remaining)
        out.append(f"z{step}" if step > 1 else "z")
        pos += step
        remaining -= step
        if pos % units_per_bar == 0 and remaining > 0:
            out.append("|")
    return out


def _emit_note_group(group: list[_QuantizedNote], dur_units: int, sharp_key: bool) -> str:
    dur_suffix = "" if dur_units == 1 else str(dur_units)
    pitches = sorted({n.pitch for n in group})
    if len(pitches) == 1:
        return _abc_note(pitches[0], sharp_key) + dur_suffix
    return "[" + "".join(_abc_note(p, sharp_key) for p in pitches) + "]" + dur_suffix


def _abc_note(pitch: int, sharp_key: bool) -> str:
    """ABC note token. Middle C = C; one octave up = c; further up = c'; below = C, etc."""
    table = _PITCH_NAMES_SHARP
    name = table[pitch % 12]
    base_letter = name[0]
    accidental = ""
    if len(name) > 1:
        accidental = "^" if name[1] == "#" else "_"
    octave = pitch // 12 - 1  # MIDI octave (C4 = octave 4)
    if octave >= 5:
        token = base_letter.lower()
        for _ in range(octave - 5):
            token += "'"
    else:
        token = base_letter.upper()
        for _ in range(4 - octave):
            token += ","
    return accidental + token


def _abc_key(key_label: str | None) -> str:
    if not key_label:
        return "C"
    parts = key_label.split()
    if len(parts) < 2:
        return "C"
    root = parts[0].replace("b", "b").replace("#", "#")
    mode = parts[1].lower()
    suffix = "m" if mode == "minor" else ""
    return f"{root}{suffix}"


def _key_uses_sharps(key_label: str | None) -> bool:
    """ABC pitch-letter choice is independent of key, but we use this hint to
    prefer enharmonic spellings later if needed. Stub: always use sharps in
    encoded note letters; the K: header tells the reader how to interpret."""
    return True


def session_to_chatmidi(session: Session, grid: str = "1/16") -> dict[str, Any]:
    """Render a Session to a ChatMIDI dict."""
    qnotes, beats_per_bar, total_bars = _quantize_session(session, grid=grid)
    key_label = _key_guess(session)
    chords, melody = _emit_chords_and_melody(qnotes, beats_per_bar)
    abc = _build_abc(
        qnotes,
        beats_per_bar=beats_per_bar,
        bpm=session.bpm,
        time_signature=session.time_signature,
        key_label=key_label,
        grid=grid,
    )

    ts_str = f"{session.time_signature[0]}/{session.time_signature[1]}"
    raw = []
    for ev in session.notes:
        raw.append({"t_ms": int(round(ev.t_on_ms)), "p": ev.pitch, "on": True, "v": ev.velocity})
        if ev.t_off_ms is not None:
            raw.append({"t_ms": int(round(ev.t_off_ms)), "p": ev.pitch, "on": False, "v": 0})
    raw.sort(key=lambda d: (d["t_ms"], not d["on"], d["p"]))

    # Sustain pedal events (CC 64) - if any were captured during the session,
    # render them in the same time base as the note events.
    sustain = [
        {"t_ms": int(round(s.t_ms)), "on": bool(s.pressed)}
        for s in session.sustain
    ]
    sustain.sort(key=lambda d: (d["t_ms"], d["on"]))

    return {
        "meta": {
            "tempo_bpm": int(round(session.bpm)),
            "time_signature": ts_str,
            "key_guess": key_label,
            "duration_bars": total_bars,
            "captured_freeform": session.captured_freeform,
            "grid": grid,
        },
        "abc": abc,
        "chords": chords,
        "melody": melody,
        "sustain": sustain,
        "raw_events": raw,
    }


def chatmidi_to_json(packet: dict[str, Any], indent: int = 2) -> str:
    return json.dumps(packet, indent=indent)


# ----------------------------------------------------------------------------
# Decoding (for Paste-and-Play)
# ----------------------------------------------------------------------------


def parse_input_to_events(text: str, default_bpm: float = 92.0) -> list[PlayEvent]:
    """Parse a pasted blob -> list of PlayEvent objects ready for the scheduler.

    Accepts:
      - ChatMIDI JSON (uses raw_events + sustain if present, else chords/melody, else abc)
      - Bare ABC text (auto-detected by leading 'X:' or 'M:'/'K:' lines)
      - Bare JSON arrays of {t_ms, p, on, v} note events
    """
    text = text.strip()
    if not text:
        return []

    if text.startswith("{") or text.startswith("["):
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict):
            evs = _events_from_chatmidi(data)
            if evs:
                return evs
            if isinstance(data.get("abc"), str):
                return _events_from_abc(data["abc"], default_bpm=default_bpm)
        elif isinstance(data, list):
            return _events_from_raw_list(data)

    if _looks_like_abc(text):
        return _events_from_abc(text, default_bpm=default_bpm)

    return []


def _looks_like_abc(text: str) -> bool:
    head = text[:200]
    return any(tag in head for tag in ("X:", "K:", "M:", "L:", "Q:"))


def _events_from_raw_list(items: list[Any]) -> list[PlayEvent]:
    out: list[PlayEvent] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        try:
            t = int(it["t_ms"])
            p = int(it["p"])
            on = bool(it["on"])
            v = int(it.get("v", 80))
        except (KeyError, ValueError, TypeError):
            continue
        if on:
            out.append(PlayEvent(t_ms=t, kind="note_on", pitch=p, velocity=v))
        else:
            out.append(PlayEvent(t_ms=t, kind="note_off", pitch=p))
    return out


def _events_from_chatmidi(packet: dict[str, Any]) -> list[PlayEvent]:
    out: list[PlayEvent] = []

    # Raw note events (preferred when present - exact MIDI reconstruction)
    raw = packet.get("raw_events")
    note_events_added = False
    if isinstance(raw, list) and raw:
        out.extend(_events_from_raw_list(raw))
        note_events_added = bool(out)

    # Sustain pedal events
    sustain = packet.get("sustain")
    if isinstance(sustain, list):
        for it in sustain:
            if not isinstance(it, dict):
                continue
            try:
                t = int(it["t_ms"])
                pressed = bool(it.get("on", it.get("pressed", False)))
            except (KeyError, ValueError, TypeError):
                continue
            out.append(PlayEvent(t_ms=t, kind="sustain", pressed=pressed))

    if note_events_added:
        return out

    # Fall back to chords + melody if raw_events absent
    bpm = float(packet.get("meta", {}).get("tempo_bpm", 92))
    ts = str(packet.get("meta", {}).get("time_signature", "4/4"))
    try:
        beats_per_bar = float(ts.split("/")[0])
    except (ValueError, IndexError):
        beats_per_bar = 4.0
    ms_per_q = 60_000.0 / max(20.0, bpm)

    def add_note(t_q: float, dur_q: float, pitch: int, vel: int) -> None:
        t_on = int(round(t_q * ms_per_q))
        t_off = int(round((t_q + dur_q) * ms_per_q))
        out.append(PlayEvent(t_ms=t_on, kind="note_on", pitch=pitch, velocity=vel))
        out.append(PlayEvent(t_ms=t_off, kind="note_off", pitch=pitch))

    for ch in packet.get("chords") or []:
        try:
            bar = int(ch["bar"])
            beat = float(ch["beat"])
            dur_q = float(ch.get("dur_q", 1.0))
            voicing = ch.get("voicing") or []
            dyn = str(ch.get("dyn", "mp"))
            t_q = (bar - 1) * beats_per_bar + (beat - 1.0)
            vel = dynamic_to_velocity(dyn)
            for nm in voicing:
                p = name_to_midi(str(nm))
                if p is not None:
                    add_note(t_q, dur_q, p, vel)
        except (KeyError, ValueError, TypeError):
            continue

    for mel in packet.get("melody") or []:
        try:
            bar = int(mel["bar"])
            beat = float(mel["beat"])
            dur_q = float(mel.get("d_q", 0.5))
            pitch = name_to_midi(str(mel["p"]))
            if pitch is None:
                continue
            vel = dynamic_to_velocity(str(mel.get("v", "mp")))
            t_q = (bar - 1) * beats_per_bar + (beat - 1.0)
            add_note(t_q, dur_q, pitch, vel)
        except (KeyError, ValueError, TypeError):
            continue

    # Dedup exact duplicate note_on (the chord top can equal a melody entry)
    seen: set[tuple[int, str, int]] = set()
    deduped: list[PlayEvent] = []
    for ev in out:
        key = (ev.t_ms, ev.kind, ev.pitch)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(ev)
    return deduped


def _events_from_abc(abc: str, default_bpm: float = 92.0) -> list[PlayEvent]:
    """Parse ABC via music21 (imported lazily). Returns PlayEvent list."""
    try:
        from music21 import converter, chord as m21chord  # noqa: F401
    except Exception:
        return []

    try:
        score = converter.parseData(abc, format="abc")
    except Exception:
        return []

    bpm = default_bpm
    for mm in score.recurse().getElementsByClass("MetronomeMark"):
        if mm.number:
            bpm = float(mm.number)
            break
    ms_per_q = 60_000.0 / max(20.0, bpm)

    out: list[PlayEvent] = []
    for n in score.recurse().notes:
        t_q = float(n.offset)
        dur_q = float(n.duration.quarterLength)
        t_on = int(round(t_q * ms_per_q))
        t_off = int(round((t_q + dur_q) * ms_per_q))
        if isinstance(n, m21chord.Chord):
            pitches = [int(p.midi) for p in n.pitches]
        else:
            try:
                pitches = [int(n.pitch.midi)]
            except Exception:
                continue
        vel = int(getattr(n.volume, "velocity", None) or 80)
        for p in pitches:
            out.append(PlayEvent(t_ms=t_on, kind="note_on", pitch=p, velocity=vel))
            out.append(PlayEvent(t_ms=t_off, kind="note_off", pitch=p))
    return out


def events_from_chatmidi_packet(packet: dict[str, Any]) -> list[PlayEvent]:
    """Public helper used by tests and the playback wiring."""
    return _events_from_chatmidi(packet)


def live_chord_for(pitches: Iterable[int]) -> str | None:
    """One-line shortcut used by the GUI's chord readout."""
    symbol, _bass = chord_detector.detect_chord(list(pitches))
    return symbol


def session_to_compact_text(session: Session, grid: str = "1/16") -> str:
    """Produce the 'live notation' human-readable line.

    Style: '| Cm7 [C-Eb-G-Bb]h | G7 [G-B-D-F]q ...'
    Falls back to the ChatMIDI 'chords' field.
    """
    packet = session_to_chatmidi(session, grid=grid)
    chords = packet.get("chords", [])
    if not chords:
        return ""
    by_bar: dict[int, list[str]] = {}
    for c in chords:
        sym = c["symbol"]
        voicing = "-".join(c["voicing"])
        dur = _dur_letter(c["dur_q"])
        by_bar.setdefault(c["bar"], []).append(f"{sym} [{voicing}]{dur}")
    lines = []
    for bar in sorted(by_bar.keys()):
        lines.append("| " + "  ".join(by_bar[bar]) + " ")
    return "".join(lines) + "|"


def _dur_letter(q: float) -> str:
    if q >= 4.0:
        return "w"
    if q >= 2.0:
        return "h"
    if q >= 1.5:
        return "q."
    if q >= 1.0:
        return "q"
    if q >= 0.75:
        return "e."
    if q >= 0.5:
        return "e"
    if q >= 0.375:
        return "s."
    return "s"
