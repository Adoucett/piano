"""NordLM v2 music engine.

Owns: MIDI in/out, FluidSynth audio, recording buffer, backing-track clock,
live chord/scale detection, lesson grading, ChatMIDI export.

Designed to keep the UI dumb: it subscribes to engine snapshots over a
WebSocket and never round-trips per note. Reuses v1 analysis modules
(ireal, changes, chord_detector, scales, voicings, lesson) without taking
on the legacy v1 API surface.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from backend.analysis import changes as changes_mod
from backend.analysis import chord_detector
from backend.analysis import ireal
from backend.analysis import scales as scales_mod
from backend.analysis.changes import ParsedChord, scale_for_chord
from backend.core import library as library_mod
from backend.core.lesson import LessonEngine
from backend.engine.fluidsynth_player import (
    BASS_CHANNEL,
    DRUM_CHANNEL,
    FluidSynthPlayer,
)
from backend.engine.soundfont_loader import soundfont_path
from backend.engine.style_base import classify, walking_bass_line
from backend.engine.voicings import VOICING_STYLES, get_voicing
from backend.midi.input_listener import MidiInputListener
from backend.midi.output_router import MidiOutputRouter
from backend.midi.ports import find_nord_input, find_nord_output


VOICING_LABELS: dict[str, tuple[str, str]] = {
    "shell_2":    ("Shell (3 + b7)",            "Bud Powell minimal LH"),
    "rootless_a": ("Rootless A (b3 5 b7 9)",    "Classic Bill Evans"),
    "rootless_b": ("Rootless B (b7 9 b3 5)",    "Inversion of A"),
    "drop_2":     ("Drop 2",                    "Richer, sustained"),
    "quartal":    ("Quartal (1 4 b7)",          "McCoy Tyner stacked 4ths"),
    "powell":     ("Powell (root oct + shell)", "Bebop LH octaves"),
}
VOICING_ORDER = ["rootless_a", "rootless_b", "shell_2", "drop_2", "quartal", "powell"]

# Mapping iRealPro style strings to drum/bass character.
_IREAL_TO_FEEL: dict[str, str] = {
    "ballad": "ballad",
    "bossa": "bossa",
    "samba": "bossa",
    "latin": "latin",
    "afro": "latin",
    "funk": "funk",
    "swing": "swing",
    "jazz": "swing",
}


@dataclass
class RecordingEvent:
    t_ms: int
    kind: str
    pitch: int = 0
    velocity: int = 0
    channel: int = 0


@dataclass
class V2State:
    midi_in: str | None = None
    midi_out: str | None = None
    audio_live: bool = False
    playing: bool = False
    recording: bool = False
    bpm: int = 100
    feel: str = "swing"  # one of swing/ballad/bossa/latin/funk
    voicing_style: str = "rootless_a"
    play_drums: bool = True
    play_bass: bool = True
    play_piano: bool = False  # default off so user has solo space
    current_bar: int = 1
    current_chord: str | None = None
    current_chord_kind: str | None = None
    current_scale: str | None = None
    current_scale_root: str | None = None
    current_scale_name: str | None = None
    current_scale_pcs: list[int] = field(default_factory=list)
    current_voicing_pitches: list[int] = field(default_factory=list)
    held: dict[int, int] = field(default_factory=dict)
    detected_chord: str | None = None
    detected_scale: str | None = None
    recorded_count: int = 0
    selected_slug: str | None = None
    selected_title: str | None = None
    mode: str = "free"  # one of free/standard/lesson/repertoire
    # lesson
    lesson_active: bool = False
    lesson_title: str | None = None
    lesson_idx: int = 0
    lesson_total: int = 0
    lesson_hits: int = 0
    lesson_misses: int = 0
    lesson_streak: int = 0
    lesson_expected: list[int] = field(default_factory=list)
    lesson_held_correct: list[int] = field(default_factory=list)
    lesson_complete: bool = False


@dataclass
class _DetectJob:
    deadline_perf: float
    held: tuple[int, ...]


class V2Engine:
    """Single-process music engine. Hot path = MIDI callback + asyncio task."""

    def __init__(self) -> None:
        self.state = V2State()
        self.listener = MidiInputListener()
        self.router = MidiOutputRouter()
        self.audio: FluidSynthPlayer | None = None
        self.queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self.recording_started_perf: float | None = None
        self.recorded: list[RecordingEvent] = []
        self.play_task: asyncio.Task | None = None
        self.selected_standard: ireal.Standard | None = None
        self._standards_cache: dict[str, ireal.Standard] = {}
        self._lesson = LessonEngine()
        self._detect_job: _DetectJob | None = None
        self._scale_pcs_for_chord: dict[str, list[int]] = {}

    # ---------------- lifecycle ----------------

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        in_port = self._safe_find(find_nord_input)
        out_port = self._safe_find(find_nord_output)
        self.state.midi_in = in_port
        self.state.midi_out = out_port
        if out_port:
            self.router.set_port(out_port)
        if in_port:
            await self.listener.start(loop, self.queue, port_name=in_port)
        self._start_audio()
        asyncio.create_task(self._midi_loop(), name="v2-midi-loop")
        asyncio.create_task(self._detect_loop(), name="v2-detect-loop")

    async def stop(self) -> None:
        await self.stop_playback()
        await self.listener.stop()
        self.router.close()
        if self.audio:
            self.audio.stop()
            self.audio = None

    # ---------------- pubsub ----------------

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=512)
        self.subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self.subscribers.discard(q)

    async def _publish(self, msg: dict[str, Any]) -> None:
        for q in list(self.subscribers):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                try:
                    q.get_nowait()
                    q.put_nowait(msg)
                except Exception:
                    pass

    # ---------------- snapshot ----------------

    def snapshot(self) -> dict[str, Any]:
        return {
            **self.state.__dict__,
            "held": dict(self.state.held),
            "current_voicing_pitches": list(self.state.current_voicing_pitches),
            "current_scale_pcs": list(self.state.current_scale_pcs),
            "lesson_expected": list(self.state.lesson_expected),
            "lesson_held_correct": list(self.state.lesson_held_correct),
        }

    # ---------------- standards ----------------

    async def list_standards(self) -> list[dict[str, Any]]:
        if not self._standards_cache:
            standards = ireal.load_catalog()
            if not standards or ireal.cache_is_stale(standards):
                standards = ireal.auto_import_if_available() or []
            seen: dict[str, int] = {}
            for std in standards:
                base = self._slugify(std.title)
                n = seen.get(base, 0)
                seen[base] = n + 1
                slug = base if n == 0 else f"{base}-{n + 1}"
                self._standards_cache[slug] = std
        return [
            {
                "slug": slug,
                "title": std.title,
                "composer": std.composer,
                "key": std.key,
                "style": std.style,
                "bars": len(std.measures),
            }
            for slug, std in self._standards_cache.items()
        ]

    async def select_standard(self, slug: str) -> dict[str, Any]:
        await self.list_standards()
        std = self._standards_cache.get(slug)
        if std is None:
            raise KeyError(slug)
        self.selected_standard = std
        self.state.selected_slug = slug
        self.state.selected_title = std.title
        self.state.mode = "standard"
        self.state.feel = self._feel_from_style(std.style)
        chart = self._chart_for(std)
        await self._publish({"type": "state", "state": self.snapshot()})
        return {"standard": self._standard_dict(slug, std), "chart": chart}

    async def play_standard(
        self,
        bpm: int | None = None,
        feel: str | None = None,
        voicing: str | None = None,
        play_drums: bool | None = None,
        play_bass: bool | None = None,
        play_piano: bool | None = None,
    ) -> None:
        if self.selected_standard is None:
            return
        await self.stop_playback()
        if bpm:
            self.state.bpm = max(40, min(260, int(bpm)))
        if feel and feel in ("swing", "ballad", "bossa", "latin", "funk"):
            self.state.feel = feel
        if voicing and voicing in VOICING_STYLES:
            self.state.voicing_style = voicing
        if play_drums is not None:
            self.state.play_drums = bool(play_drums)
        if play_bass is not None:
            self.state.play_bass = bool(play_bass)
        if play_piano is not None:
            self.state.play_piano = bool(play_piano)
        self.state.playing = True
        self.play_task = asyncio.create_task(
            self._play_standard_loop(), name="v2-standard-clock"
        )
        await self._publish({"type": "state", "state": self.snapshot()})

    async def stop_playback(self) -> None:
        if self.play_task and not self.play_task.done():
            self.play_task.cancel()
            try:
                await self.play_task
            except (asyncio.CancelledError, Exception):
                pass
        self.play_task = None
        self.state.playing = False
        self._all_notes_off()
        await self._publish({"type": "state", "state": self.snapshot()})

    async def panic(self) -> None:
        """Force-stop everything making sound and clear all hung notes.

        Used by the Panic button, Escape shortcut, and the WebSocket
        last-disconnect handler. Idempotent and safe to call repeatedly.
        """
        if self.play_task and not self.play_task.done():
            self.play_task.cancel()
            try:
                await self.play_task
            except (asyncio.CancelledError, Exception):
                pass
        self.play_task = None
        self.state.playing = False
        self.state.recording = False
        self.recording_started_perf = None
        # Two passes of all-notes-off + a fresh CC123 on every channel —
        # belt-and-braces because a single CC sometimes gets dropped if
        # the synth was mid-noteon when we called it.
        for _ in range(2):
            self._all_notes_off()
        await self._publish({"type": "state", "state": self.snapshot()})

    async def seek_bar(self, bar: int) -> None:
        # Implemented as a soft restart at the requested bar boundary.
        if self.selected_standard is None:
            return
        bars = self.selected_standard.measures or []
        if not bars:
            return
        target_idx = max(0, min(len(bars) - 1, int(bar) - 1))
        self.state.current_bar = target_idx + 1
        # Update chord display immediately even if not playing
        bar_chords = bars[target_idx]
        parsed = [c for c in (changes_mod.parse_chord_symbol(s) for s in bar_chords) if c]
        if parsed:
            self._apply_chord(parsed[0])
        await self._publish({"type": "state", "state": self.snapshot()})

    # ---------------- recording ----------------

    async def start_recording(self) -> None:
        self.recorded = []
        self.recording_started_perf = time.perf_counter()
        self.state.recording = True
        self.state.recorded_count = 0
        await self._publish({"type": "state", "state": self.snapshot()})

    async def stop_recording(self) -> None:
        self.state.recording = False
        self.recording_started_perf = None
        await self._publish({"type": "state", "state": self.snapshot()})

    async def play_recording(self) -> None:
        if not self.recorded:
            return
        events = list(self.recorded)
        t0 = time.perf_counter()
        for ev in events:
            await asyncio.sleep(max(0.0, (t0 + ev.t_ms / 1000.0) - time.perf_counter()))
            if ev.kind == "note_on" and ev.velocity > 0:
                self.router.note_on(ev.pitch, ev.velocity, ev.channel)
                if self.audio and self.state.audio_live:
                    self.audio.noteon(0, ev.pitch, ev.velocity)
            elif ev.kind in ("note_off", "note_on"):
                self.router.note_off(ev.pitch, ev.channel)
                if self.audio and self.state.audio_live:
                    self.audio.noteoff(0, ev.pitch)

    def clear_recording(self) -> None:
        self.recorded = []
        self.state.recorded_count = 0

    def chatmidi_packet(self) -> dict[str, Any]:
        """Render the current recording as a ChatMIDI JSON packet.

        Only note_on/note_off events become melody/chord material. Sustain
        pedal (CC 64) is preserved as a separate ``sustain`` array. Other
        CCs are dropped — they pollute the JSON with no LLM value.

        The timeline is zeroed to the first note-on so bar 1 / beat 1
        always lines up with the user's first attack rather than the
        click-to-record latency.
        """
        bpm = self.state.bpm or 100
        ts = "4/4"
        beats_per_bar = 4
        ms_per_q = 60_000.0 / max(20.0, float(bpm))
        # Onset-grouping window — two-handed simultaneity is rarely
        # tighter than a few ms but rarely sloppier than ~60 ms (matches
        # the LessonEngine's _ONSET_TOLERANCE_MS).
        onset_window_ms = 60

        # Find the first real note attack — the user usually clicks
        # Record a moment before they start playing, and we don't want
        # those leading 11 seconds in the export.
        note_events = [
            ev for ev in self.recorded
            if ev.kind in ("note_on", "note_off") and ev.pitch > 0
        ]
        if not note_events:
            return {
                "meta": {
                    "tempo_bpm": int(bpm),
                    "time_signature": ts,
                    "captured_freeform": True,
                    "duration_ms": 0,
                    "note_count": 0,
                },
                "abc": "",
                "chords": [],
                "melody": [],
                "sustain": [],
                "raw_events": [],
            }
        first_attack_ms = min(
            ev.t_ms for ev in note_events
            if ev.kind == "note_on" and ev.velocity > 0
        )

        raw_events: list[dict[str, Any]] = []
        sustain_events: list[dict[str, Any]] = []
        opens: dict[int, tuple[int, int]] = {}
        notes: list[dict[str, Any]] = []
        for ev in self.recorded:
            t_ms = ev.t_ms - first_attack_ms
            if ev.kind == "sustain":
                sustain_events.append({"t_ms": t_ms, "on": ev.velocity >= 64})
                continue
            if ev.kind == "cc":
                # Drop other CCs — they don't carry musical info we render.
                continue
            if ev.kind not in ("note_on", "note_off") or ev.pitch <= 0:
                continue
            if t_ms < 0:
                continue
            on = ev.kind == "note_on" and ev.velocity > 0
            raw_events.append(
                {"t_ms": t_ms, "p": ev.pitch, "on": on, "v": ev.velocity}
            )
            if on:
                opens[ev.pitch] = (t_ms, ev.velocity)
            else:
                pair = opens.pop(ev.pitch, None)
                if pair is None:
                    continue
                start_ms, vel = pair
                start_q = (start_ms / ms_per_q)
                dur_q = max(0.25, (t_ms - start_ms) / ms_per_q)
                bar = int(start_q // beats_per_bar) + 1
                beat = (start_q % beats_per_bar) + 1.0
                notes.append({
                    "pitch": ev.pitch,
                    "velocity": vel,
                    "t_ms": start_ms,
                    "t_q": round(start_q, 4),
                    "dur_q": round(dur_q, 4),
                    "bar": bar,
                    "beat": round(beat, 3),
                })
        notes.sort(key=lambda n: (n["t_ms"], n["pitch"]))

        # Group simultaneous attacks within ``onset_window_ms`` so a
        # two-handed comp registers as one chord, not seven melody notes.
        groups: list[list[dict[str, Any]]] = []
        for n in notes:
            if groups and (n["t_ms"] - groups[-1][0]["t_ms"]) <= onset_window_ms:
                groups[-1].append(n)
            else:
                groups.append([n])

        chord_events: list[dict[str, Any]] = []
        melody_events: list[dict[str, Any]] = []
        last_chord: str | None = None
        for grp in groups:
            top = max(grp, key=lambda n: n["pitch"])
            melody_events.append({
                "bar": top["bar"],
                "beat": top["beat"],
                "p": chord_detector.midi_to_name(top["pitch"]),
                "d_q": round(top["dur_q"], 3),
                "v": _vel_to_dyn(top["velocity"]),
            })
            pitches = sorted({n["pitch"] for n in grp})
            if len(pitches) >= 3:
                sym, _bass = chord_detector.detect_chord(pitches)
                if sym and sym != last_chord:
                    chord_events.append({
                        "bar": grp[0]["bar"],
                        "beat": grp[0]["beat"],
                        "symbol": sym,
                        "voicing": [chord_detector.midi_to_name(p) for p in pitches],
                        "d_q": round(max(n["dur_q"] for n in grp), 3),
                        "v": _vel_to_dyn(int(sum(n["velocity"] for n in grp) / len(grp))),
                    })
                    last_chord = sym
        duration_ms = max((e["t_ms"] for e in raw_events), default=0)
        return {
            "meta": {
                "tempo_bpm": int(bpm),
                "time_signature": ts,
                "captured_freeform": True,
                "duration_ms": int(duration_ms),
                "note_count": len(notes),
            },
            "abc": _build_abc(notes, beats_per_bar),
            "chords": chord_events,
            "melody": melody_events,
            "sustain": sustain_events,
            "raw_events": raw_events,
        }

    def chatmidi_text(self) -> str:
        return json.dumps(self.chatmidi_packet(), indent=2)

    # ---------------- voicing/coaching ----------------

    def voicings_for(self, chord_symbol: str, target_low: int = 60) -> dict[str, Any]:
        chord = changes_mod.parse_chord_symbol(chord_symbol)
        if chord is None:
            return {"chord": chord_symbol, "voicings": []}
        out: list[dict[str, Any]] = []
        for vid in VOICING_ORDER:
            if vid not in VOICING_STYLES:
                continue
            try:
                pitches = list(get_voicing(vid)(chord, target_low))
            except Exception:
                pitches = []
            label, descr = VOICING_LABELS.get(vid, (vid, ""))
            out.append({
                "id": vid,
                "label": label,
                "description": descr,
                "pitches": pitches,
            })
        return {"chord": chord.display, "voicings": out}

    def coaching_for(self, chord_symbol: str) -> dict[str, Any]:
        chord = changes_mod.parse_chord_symbol(chord_symbol)
        if chord is None:
            return {}
        kind = classify(chord)
        scale_root, scale_name, alts = scale_for_chord(chord)
        root_pc = scales_mod.root_to_pc(chord.root)
        spell = lambda pc: scales_mod.pc_to_name(pc % 12, root_for_spelling=chord.root)
        guide_intervals = {"maj": [4, 11], "min": [3, 10], "dom": [4, 10],
                           "m7b5": [3, 10], "dim7": [3, 9], "sus": [5, 10],
                           "aug": [4, 10]}.get(kind, [4, 10])
        color_intervals = {"maj": [2, 6], "min": [2, 9], "dom": [2, 9],
                           "m7b5": [2], "dim7": [2], "sus": [2], "aug": [2]}.get(kind, [])
        guide_tones = [spell(root_pc + i) for i in guide_intervals] if root_pc is not None else []
        color_tones = [spell(root_pc + i) for i in color_intervals] if root_pc is not None else []
        scale_tones = scales_mod.scale_note_names(scale_root, scale_name)
        return {
            "chord": chord.display,
            "kind": kind,
            "scale": f"{scale_root} {scale_name}",
            "scale_root": scale_root,
            "scale_name": scale_name,
            "guide_tones": guide_tones,
            "color_tones": color_tones,
            "scale_tones": scale_tones,
            "alternatives": list(alts),
        }

    # ---------------- lessons ----------------

    async def load_lesson_from_packet(self, packet: dict[str, Any], title: str) -> None:
        self._lesson.load_packet(packet)
        self.state.lesson_active = self._lesson.active
        self.state.lesson_title = title
        self.state.lesson_total = self._lesson.total_steps
        self.state.lesson_idx = self._lesson.current_idx
        self.state.lesson_hits = self._lesson.hits
        self.state.lesson_misses = self._lesson.misses
        self.state.lesson_streak = self._lesson.streak
        self.state.lesson_complete = self._lesson.is_complete
        self.state.lesson_expected = sorted(self._lesson.expected_pitches())
        self.state.lesson_held_correct = sorted(self._lesson.held_correct())
        self.state.mode = "lesson"
        await self._publish({"type": "state", "state": self.snapshot()})

    async def lesson_reset(self) -> None:
        self._lesson.reset()
        self._sync_lesson_state()
        await self._publish({"type": "state", "state": self.snapshot()})

    async def lesson_skip(self) -> None:
        self._lesson.skip_step()
        self._sync_lesson_state()
        await self._publish({"type": "state", "state": self.snapshot()})

    async def lesson_back(self) -> None:
        self._lesson.go_back()
        self._sync_lesson_state()
        await self._publish({"type": "state", "state": self.snapshot()})

    async def lesson_stop(self) -> None:
        self._lesson.stop()
        self.state.lesson_active = False
        self.state.mode = "free"
        await self._publish({"type": "state", "state": self.snapshot()})

    def _sync_lesson_state(self) -> None:
        self.state.lesson_active = self._lesson.active
        self.state.lesson_idx = self._lesson.current_idx
        self.state.lesson_total = self._lesson.total_steps
        self.state.lesson_hits = self._lesson.hits
        self.state.lesson_misses = self._lesson.misses
        self.state.lesson_streak = self._lesson.streak
        self.state.lesson_complete = self._lesson.is_complete
        self.state.lesson_expected = sorted(self._lesson.expected_pitches())
        self.state.lesson_held_correct = sorted(self._lesson.held_correct())

    # ---------------- library ----------------

    def list_library(self) -> list[dict[str, Any]]:
        return [
            {
                "filename": e.filename,
                "title": e.title,
                "saved_at": e.saved_at,
                "bars": e.bars,
                "bpm": e.bpm,
                "key_guess": e.key_guess,
                "display": e.display,
            }
            for e in library_mod.list_recordings()
        ]

    def save_library(self, title: str) -> dict[str, Any]:
        packet = self.chatmidi_packet()
        entry = library_mod.save_recording(title, packet)
        return {"filename": entry.filename, "title": entry.title}

    def load_library(self, filename: str) -> dict[str, Any] | None:
        return library_mod.load_recording(filename)

    def delete_library(self, filename: str) -> bool:
        try:
            return bool(library_mod.delete_recording(filename))
        except AttributeError:
            return False

    # ---------------- midi loop ----------------

    async def _midi_loop(self) -> None:
        while True:
            ev = await self.queue.get()
            kind = ev.get("kind")
            pitch = int(ev.get("pitch") or 0)
            velocity = int(ev.get("velocity") or 0)
            channel = int(ev.get("channel") or 0)
            chord_changed = False
            if kind == "note_on" and velocity > 0:
                self.state.held[pitch] = velocity
                if self.state.lesson_active and not self._lesson.is_complete:
                    res = self._lesson.on_note_on(pitch)
                    self._sync_lesson_state()
                    await self._publish(
                        {
                            "type": "lesson",
                            "result": {
                                "correct": res["correct"],
                                "advanced": res["advanced"],
                                "completed": res["completed"],
                                "expected": sorted(res["expected"]),
                                "held": sorted(res["held"]),
                            },
                            "state": self.snapshot(),
                        }
                    )
            elif kind in ("note_off", "note_on"):
                self.state.held.pop(pitch, None)
                if self.state.lesson_active:
                    self._lesson.on_note_off(pitch)
                    self._sync_lesson_state()
            if self.state.recording and self.recording_started_perf is not None:
                # Only record events worth writing into ChatMIDI: notes and
                # the sustain pedal. Everything else (other CCs, malformed
                # events) gets dropped here so the recorded buffer stays
                # honest.
                if kind in ("note_on", "note_off") and pitch > 0:
                    self.recorded.append(
                        RecordingEvent(
                            t_ms=int((time.perf_counter() - self.recording_started_perf) * 1000),
                            kind=str(kind),
                            pitch=pitch,
                            velocity=velocity,
                            channel=channel,
                        )
                    )
                    self.state.recorded_count = len(self.recorded)
                elif kind == "sustain":
                    self.recorded.append(
                        RecordingEvent(
                            t_ms=int((time.perf_counter() - self.recording_started_perf) * 1000),
                            kind="sustain",
                            pitch=0,
                            velocity=int(ev.get("value") or velocity or 0),
                            channel=channel,
                        )
                    )
                    self.state.recorded_count = len(self.recorded)
            # Schedule a debounced chord-detect for the held set.
            self._detect_job = _DetectJob(
                deadline_perf=time.perf_counter() + 0.05,
                held=tuple(sorted(self.state.held.keys())),
            )
            await self._publish(
                {
                    "type": "midi",
                    "event": {
                        "kind": kind,
                        "pitch": pitch,
                        "velocity": velocity,
                        "channel": channel,
                    },
                    "state": self.snapshot(),
                }
            )

    async def _detect_loop(self) -> None:
        while True:
            await asyncio.sleep(0.03)
            job = self._detect_job
            if job is None:
                continue
            now = time.perf_counter()
            if now < job.deadline_perf:
                continue
            self._detect_job = None
            held = job.held
            if len(held) < 2:
                if self.state.detected_chord or self.state.detected_scale:
                    self.state.detected_chord = None
                    self.state.detected_scale = None
                    await self._publish({"type": "state", "state": self.snapshot()})
                continue
            try:
                sym, _bass = chord_detector.detect_chord(list(held))
            except Exception:
                continue
            if not sym:
                continue
            chord = changes_mod.parse_chord_symbol(sym)
            if chord is None:
                continue
            scale_root, scale_name, _alts = scale_for_chord(chord)
            display = chord.display
            self.state.detected_chord = display
            self.state.detected_scale = f"{scale_root} {scale_name}"
            # Only update the live scale highlight while playing freely
            if self.state.mode == "free" and not self.state.playing:
                self._apply_scale(scale_root, scale_name)
                self.state.current_chord = display
            await self._publish({"type": "state", "state": self.snapshot()})

    # ---------------- standards playback ----------------

    async def _play_standard_loop(self) -> None:
        assert self.selected_standard is not None
        bars = self.selected_standard.measures or []
        if not bars:
            return
        try:
            while True:
                beat_s = 60.0 / max(20, self.state.bpm)
                bar_idx = (self.state.current_bar - 1) % len(bars)
                bar_chords = bars[bar_idx]
                parsed = [
                    c for c in (changes_mod.parse_chord_symbol(s) for s in bar_chords) if c
                ]
                if not parsed:
                    self.state.current_bar = (bar_idx + 1) % len(bars) + 1
                    continue
                first = parsed[0]
                next_chord = self._lookahead_chord(bars, bar_idx, parsed)
                self._apply_chord(first)
                await self._publish({"type": "bar", "state": self.snapshot()})
                await self._play_bar(parsed, next_chord, beat_s)
                self.state.current_bar = (bar_idx + 1) % len(bars) + 1
        finally:
            self.state.playing = False
            self._all_notes_off()

    def _lookahead_chord(
        self, bars: list[list[str]], bar_idx: int, parsed_now: list[ParsedChord]
    ) -> ParsedChord | None:
        if len(parsed_now) > 1:
            return parsed_now[1]
        nxt_idx = (bar_idx + 1) % len(bars)
        for s in bars[nxt_idx]:
            c = changes_mod.parse_chord_symbol(s)
            if c is not None:
                return c
        return None

    async def _play_bar(
        self, chords: list[ParsedChord], next_chord: ParsedChord | None, beat_s: float
    ) -> None:
        chord = chords[0]
        line = walking_bass_line(chord, next_chord, beats_per_bar=4, octave_base=36)
        for beat in range(4):
            t0 = time.perf_counter()
            if self.state.play_bass and line and self.audio and self.state.audio_live:
                bass_pitch = line[min(beat, len(line) - 1)]
                self.audio.noteon(BASS_CHANNEL, bass_pitch, 86)
                asyncio.get_running_loop().call_later(
                    beat_s * 0.85,
                    lambda p=bass_pitch: self.audio.noteoff(BASS_CHANNEL, p) if self.audio else None,
                )
            if self.state.play_drums and self.audio and self.state.audio_live:
                self._drum_hit(beat)
            if self.state.play_piano and self.state.current_voicing_pitches:
                # Fire piano voicing on beat 1 only, comping-style
                if beat == 0:
                    for p in self.state.current_voicing_pitches:
                        if self.audio and self.state.audio_live:
                            self.audio.noteon(0, p, 64)
                    asyncio.get_running_loop().call_later(
                        beat_s * 1.6,
                        lambda ps=list(self.state.current_voicing_pitches): [
                            self.audio.noteoff(0, p) if self.audio else None for p in ps
                        ],
                    )
            elapsed = time.perf_counter() - t0
            await asyncio.sleep(max(0.0, beat_s - elapsed))

    def _drum_hit(self, beat: int) -> None:
        if not self.audio:
            return
        feel = self.state.feel
        if feel == "swing":
            # ride on every beat, hat on 2 + 4
            self.audio.noteon(DRUM_CHANNEL, 51, 70)
            asyncio.get_running_loop().call_later(0.18, lambda: self.audio.noteoff(DRUM_CHANNEL, 51) if self.audio else None)
            if beat in (1, 3):
                self.audio.noteon(DRUM_CHANNEL, 42, 78)
                asyncio.get_running_loop().call_later(0.12, lambda: self.audio.noteoff(DRUM_CHANNEL, 42) if self.audio else None)
        elif feel == "bossa":
            if beat == 0:
                self.audio.noteon(DRUM_CHANNEL, 35, 88)  # kick
            self.audio.noteon(DRUM_CHANNEL, 39, 64)  # clap-ish (rim)
            asyncio.get_running_loop().call_later(0.12, lambda: self.audio.noteoff(DRUM_CHANNEL, 39) if self.audio else None)
        elif feel == "ballad":
            if beat in (1, 3):
                self.audio.noteon(DRUM_CHANNEL, 38, 50)  # soft snare
                asyncio.get_running_loop().call_later(0.18, lambda: self.audio.noteoff(DRUM_CHANNEL, 38) if self.audio else None)
        elif feel == "funk":
            if beat == 0:
                self.audio.noteon(DRUM_CHANNEL, 35, 96)
            if beat == 2:
                self.audio.noteon(DRUM_CHANNEL, 38, 90)
            self.audio.noteon(DRUM_CHANNEL, 42, 70)
            asyncio.get_running_loop().call_later(0.1, lambda: self.audio.noteoff(DRUM_CHANNEL, 42) if self.audio else None)
        else:  # latin
            self.audio.noteon(DRUM_CHANNEL, 64, 72)  # low conga
            asyncio.get_running_loop().call_later(0.12, lambda: self.audio.noteoff(DRUM_CHANNEL, 64) if self.audio else None)

    def _apply_chord(self, chord: ParsedChord) -> None:
        scale_root, scale_name, _alts = scale_for_chord(chord)
        self.state.current_chord = chord.display
        self.state.current_chord_kind = classify(chord)
        self._apply_scale(scale_root, scale_name)
        # Compute current voicing
        try:
            pitches = list(get_voicing(self.state.voicing_style)(chord, 60))
        except Exception:
            pitches = []
        self.state.current_voicing_pitches = pitches

    def _apply_scale(self, scale_root: str, scale_name: str) -> None:
        self.state.current_scale = f"{scale_root} {scale_name}"
        self.state.current_scale_root = scale_root
        self.state.current_scale_name = scale_name
        try:
            pcs = scales_mod.scale_pitch_classes(scale_root, scale_name)
        except Exception:
            pcs = []
        self.state.current_scale_pcs = list(pcs)

    # ---------------- audio ----------------

    def _start_audio(self) -> None:
        sf = soundfont_path()
        if sf is None:
            self.state.audio_live = False
            return
        audio = FluidSynthPlayer()
        ok = audio.start(sf)
        if not ok:
            self.state.audio_live = False
            return
        self.audio = audio
        self.state.audio_live = bool(getattr(audio, "_driver_started", False))

    def _all_notes_off(self) -> None:
        # Cover every channel the engine ever uses + the FluidSynth bass
        # channel that lives at index 32. Two passes per channel: CC 123
        # (all-notes-off) and CC 120 (all-sound-off, harder kill). Plus
        # an explicit per-pitch note-off on every held key tracked in
        # state, so a stuck-note can't survive a CC drop.
        for channel in (0, 1, 9, 32):
            try:
                self.router.all_notes_off(channel)
            except Exception:
                pass
            try:
                self.router.control_change(120, 0, channel=channel)
            except Exception:
                pass
        for pitch in list(self.state.held.keys()):
            try:
                self.router.note_off(pitch, channel=0)
            except Exception:
                pass
        self.state.held.clear()
        if self.audio:
            try:
                self.audio.all_notes_off()
            except Exception:
                pass
            # FluidSynth: also explicitly silence the bass + drum channels
            # in case the synth has 256 channels and CC 123 didn't reach them.
            try:
                for ch in (0, 1, 9, BASS_CHANNEL, DRUM_CHANNEL):
                    self.audio.cc(ch, 120, 0)  # all-sound-off
                    self.audio.cc(ch, 123, 0)  # all-notes-off
            except Exception:
                pass

    # ---------------- helpers ----------------

    @staticmethod
    def _safe_find(fn: Callable[[], str | None]) -> str | None:
        try:
            return fn()
        except Exception:
            return None

    @staticmethod
    def _slugify(title: str) -> str:
        s = re.sub(r"[^\w\s-]", "", (title or "").strip().lower())
        return re.sub(r"[-\s]+", "-", s).strip("-") or "untitled"

    @staticmethod
    def _chart_for(std: ireal.Standard) -> list[dict[str, Any]]:
        return [
            {"bar": i + 1, "chords": list(bar)}
            for i, bar in enumerate(std.measures or [])
        ]

    @staticmethod
    def _standard_dict(slug: str, std: ireal.Standard) -> dict[str, Any]:
        return {
            "slug": slug,
            "title": std.title,
            "composer": std.composer,
            "key": std.key,
            "style": std.style,
            "time_signature": list(std.time_signature),
            "bpm": std.bpm,
        }

    @staticmethod
    def _feel_from_style(style: str) -> str:
        s = (style or "").lower()
        for kw, feel in _IREAL_TO_FEEL.items():
            if kw in s:
                return feel
        return "swing"


def _vel_to_dyn(v: int) -> str:
    if v >= 110: return "ff"
    if v >= 90: return "f"
    if v >= 68: return "mf"
    if v >= 48: return "mp"
    if v >= 30: return "p"
    return "pp"


_ABC_PC = ["C", "^C", "D", "^D", "E", "F", "^F", "G", "^G", "A", "^A", "B"]


def _abc_pitch(pitch: int) -> str:
    name = _ABC_PC[pitch % 12]
    octave = (pitch // 12) - 1
    if octave >= 5:
        return name.lower() + "'" * (octave - 5)
    if octave == 4:
        return name
    return name + "," * (4 - octave)


def _abc_dur(dur_q: float) -> str:
    sixteenths = max(1, int(round(dur_q * 4)))
    return "" if sixteenths == 1 else str(sixteenths)


def _build_abc(notes: list[dict[str, Any]], beats_per_bar: int) -> str:
    if not notes:
        return ""
    header = ["X:1", "T:Live Capture", f"M:{beats_per_bar}/4", "L:1/16", "K:C"]
    body: list[str] = []
    for n in notes[:512]:
        body.append(f"{_abc_pitch(int(n['pitch']))}{_abc_dur(float(n['dur_q']))}")
    return "\n".join(header) + "\n" + " ".join(body) + " |"
