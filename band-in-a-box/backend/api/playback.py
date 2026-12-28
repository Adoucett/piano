"""Playback transport API (Phase 4: full backing band).

Endpoints
---------

``POST /api/playback/play``
    Start the backing band. Body fields:

    ``chords``           list[str] **or** a single string ("Cm7 | F7 | ...")
    ``bpm``              int (default 120)
    ``time_signature``   "4/4", "3/4", etc. (default "4/4")
    ``style``            "swing"/"bossa"/"latin"/"funk"/"ballad"/"uptempo"/"waltz"
                         If omitted/empty we auto-pick from ``ireal_style`` if
                         supplied, else default to "swing".
    ``ireal_style``      Optional iRealPro style string ("Medium Swing", ...)
                         used when ``style`` is omitted.

``POST /api/playback/stop``
    Halt the master clock and silence every channel.

``POST /api/playback/tempo``  (body: ``{ "bpm": int }``)
    Smooth tempo change applied at the next bar boundary.

``POST /api/playback/style``  (body: ``{ "style": str }``)
    Switch styles; takes effect at the next bar boundary.

Side-effects
------------

- On the first ``/play`` we ensure a SoundFont is downloaded (synchronous;
  if it's missing we return ``{"error": "soundfont_missing", ...}`` and
  spawn a background download).
- The master clock emits ``bar_start`` events through the MidiHub so every
  connected WebSocket gets ``{kind: "bar_start", bar, chord, scale_root,
  scale_name}`` when each new chord begins.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..analysis import changes as changes_mod
from ..analysis.changes import ParsedChord
from ..analysis.sections import SectionMark, parse_irealpro_sections
from ..analysis.song_form import SongForm
from ..engine import soundfont_loader
from ..engine.fluidsynth_player import (
    BASS_CHANNEL,
    DRUM_CHANNEL,
    FluidSynthPlayer,
)
from ..engine.master_clock import MasterClock
from ..engine.style_engine import (
    STYLE_NAMES,
    default_voicing_for_style,
    get_style,
    style_for_ireal,
)
from ..engine.voicings import VOICING_STYLES


log = logging.getLogger("nordlm.backend.api.playback")
router = APIRouter()


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------

class PlayRequest(BaseModel):
    chords: list[str] | str | None = Field(
        None,
        description="Chord symbols (list or '|'-separated string).",
    )
    bars: list[list[str]] | None = Field(
        None,
        description=(
            "v2 multi-chord-per-bar shape. Each entry is the list of chord "
            "strings in one source bar (length 1-4). Preferred over `chords` "
            "for jazz standards where bars often pack two chords (ii-V) — the "
            "master clock splits each bar's beats across the chord(s)."
        ),
    )
    bpm: int = Field(120, ge=20, le=300)
    time_signature: str = Field("4/4")
    style: str | None = Field(
        None,
        description=(
            "swing/bossa/latin/funk/ballad/uptempo/waltz. "
            "If omitted, auto-picked from `ireal_style` (or 'swing')."
        ),
    )
    ireal_style: str | None = Field(
        None,
        description="iRealPro style field, used when `style` is omitted.",
    )
    chord_string: str | None = Field(
        None,
        description=(
            "Raw iRealPro chord_string. When provided, the backend parses "
            "section repeats / endings / D.S. / D.C. / Coda / Fine and the "
            "master clock walks the form rather than the flat chord list."
        ),
    )
    sections: list[dict] | None = Field(
        None,
        description=(
            "Pre-parsed list of SectionMark dicts. When supplied alongside "
            "`chords` (as a list), the clock walks repeats/endings without "
            "needing the raw chord_string."
        ),
    )
    voicing_style: str | None = Field(
        None,
        description=(
            "Piano voicing style name. One of "
            "rootless_a / rootless_b / drop_2 / quartal / shell_2 / powell. "
            "Omit to pick the per-style default (e.g. drop_2 for ballads)."
        ),
    )
    transpose: int = Field(
        0,
        ge=-12,
        le=12,
        description=(
            "Live transpose (semitones, -12..12). Applied to dispatched "
            "piano + bass pitches AND to the chord display strings in "
            "bar_start / chord_change WS broadcasts."
        ),
    )
    count_in_bars: int = Field(
        0,
        ge=0,
        le=2,
        description=(
            "Bars of silent count-in clicks before the form starts. "
            "Each beat emits a `count_in` WS event."
        ),
    )


class TempoRequest(BaseModel):
    bpm: int = Field(..., ge=20, le=300)


class StyleRequest(BaseModel):
    style: str = Field(...)


class VoicingRequest(BaseModel):
    style: str = Field(..., description="Voicing style name; see VOICING_STYLES")


class TransposeRequest(BaseModel):
    semitones: int = Field(..., ge=-12, le=12)


class MuteRequest(BaseModel):
    drums: bool | None = None
    bass: bool | None = None
    piano: bool | None = None


class SeekRequest(BaseModel):
    bar: int = Field(..., ge=0)


# ---------------------------------------------------------------------------
# Module-level state (single-process backend, single backing band)
# ---------------------------------------------------------------------------

_state: dict[str, Any] = {
    "fluid": None,             # FluidSynthPlayer
    "clock": None,             # MasterClock
    "soundfont_path": None,    # Path | None
    "last_play": None,         # last successful PlayRequest payload
}


def _parse_ts(ts: str) -> tuple[int, int]:
    try:
        a, b = ts.split("/", 1)
        return (int(a.strip()), int(b.strip()))
    except (ValueError, AttributeError):
        return (4, 4)


def _coerce_chord_list(chords: list[str] | str) -> list[ParsedChord]:
    if isinstance(chords, str):
        return changes_mod.parse_progression(chords)
    out: list[ParsedChord] = []
    for token in chords or []:
        c = changes_mod.parse_chord_symbol(str(token))
        if c is not None:
            out.append(c)
    return out


def _coerce_bars(bars: list[list[str]]) -> list[list[ParsedChord]]:
    """Parse the v2 multi-chord-per-bar shape into ParsedChord lists.
    Skips unparseable chord strings and drops bars that end up empty."""
    out: list[list[ParsedChord]] = []
    for bar in bars or []:
        parsed_bar: list[ParsedChord] = []
        for token in bar or []:
            c = changes_mod.parse_chord_symbol(str(token))
            if c is not None:
                parsed_bar.append(c)
        if parsed_bar:
            out.append(parsed_bar)
    return out


def _ensure_fluid() -> FluidSynthPlayer:
    fluid = _state.get("fluid")
    if isinstance(fluid, FluidSynthPlayer) and fluid.started:
        return fluid

    sf_path = soundfont_loader.soundfont_path()
    if sf_path is None:
        # Fire off a background download for next time but raise here so
        # the API caller knows we couldn't start audio yet.
        soundfont_loader.schedule_async_download()
        raise SoundfontMissing()

    fluid = FluidSynthPlayer()
    ok = fluid.start(sf_path)
    if not ok:
        log.warning(
            "FluidSynth did not start (driver/lib unavailable); "
            "events will dispatch silently."
        )
    _state["fluid"] = fluid
    _state["soundfont_path"] = sf_path
    return fluid


class SoundfontMissing(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# Master clock construction
# ---------------------------------------------------------------------------

def _build_clock(request: Request) -> MasterClock:
    """Wire the dispatch callbacks for piano (Nord) + bass + drums (FluidSynth)
    and the on_bar_start broadcast through the MidiHub.
    """
    router_out = request.app.state.midi_router
    hub = request.app.state.midi_hub

    def piano_on(pitch: int, velocity: int) -> None:
        fluid: FluidSynthPlayer | None = _state.get("fluid")
        has_nord = bool(getattr(router_out, "has_target", False))
        if has_nord:
            try:
                router_out.note_on(pitch, velocity, channel=0)
                return
            except Exception as exc:  # noqa: BLE001
                log.debug("piano_on Nord failed: %s", exc)
        if fluid is not None and getattr(fluid, "_driver_started", False):
            fluid.noteon(0, pitch, velocity)

    def piano_off(pitch: int) -> None:
        fluid: FluidSynthPlayer | None = _state.get("fluid")
        has_nord = bool(getattr(router_out, "has_target", False))
        if has_nord:
            try:
                router_out.note_off(pitch, channel=0)
                return
            except Exception as exc:  # noqa: BLE001
                log.debug("piano_off Nord failed: %s", exc)
        if fluid is not None and getattr(fluid, "_driver_started", False):
            fluid.noteoff(0, pitch)

    # ----- bass + drums via FluidSynth ------------------------------------
    def bass_on(pitch: int, velocity: int) -> None:
        fluid: FluidSynthPlayer | None = _state.get("fluid")
        if fluid is not None and getattr(fluid, "_driver_started", False):
            fluid.noteon(BASS_CHANNEL, pitch, velocity)

    def bass_off(pitch: int) -> None:
        fluid: FluidSynthPlayer | None = _state.get("fluid")
        if fluid is not None and getattr(fluid, "_driver_started", False):
            fluid.noteoff(BASS_CHANNEL, pitch)

    def drum_on(pitch: int, velocity: int) -> None:
        fluid: FluidSynthPlayer | None = _state.get("fluid")
        if fluid is not None and getattr(fluid, "_driver_started", False):
            fluid.noteon(DRUM_CHANNEL, pitch, velocity)

    def drum_off(pitch: int) -> None:
        fluid: FluidSynthPlayer | None = _state.get("fluid")
        if fluid is not None and getattr(fluid, "_driver_started", False):
            fluid.noteoff(DRUM_CHANNEL, pitch)

    # ----- bar-start broadcast --------------------------------------------
    def on_bar_start(
        bar_idx: int,
        chord: ParsedChord,
        scale_root: str,
        scale_name: str,
        form_bar=None,
    ) -> None:
        try:
            payload = {
                "kind": "bar_start",
                "bar": int(bar_idx),
                "chord": chord.display,
                "scale_root": scale_root,
                "scale_name": scale_name,
            }
            if form_bar is not None:
                payload["source_bar"] = int(form_bar.source_bar)
                if form_bar.section_label:
                    payload["section_label"] = form_bar.section_label
                if form_bar.ending:
                    payload["ending"] = form_bar.ending
                if form_bar.is_coda:
                    payload["coda"] = True
                if form_bar.is_fine:
                    payload["fine"] = True
            hub.publish(payload)
        except Exception as exc:  # noqa: BLE001
            log.debug("bar_start publish failed: %s", exc)

    # ----- count-in broadcast (per beat) ---------------------------------
    def on_count_in(beat: int, total: int) -> None:
        try:
            hub.publish({"kind": "count_in", "beat": int(beat), "total": int(total)})
        except Exception as exc:  # noqa: BLE001
            log.debug("count_in publish failed: %s", exc)

    # ----- chord-change broadcast (fires for every sub-bar chord) --------
    def on_chord_change(**kw: Any) -> None:
        try:
            payload: dict[str, Any] = {
                "kind": "chord_change",
                "bar": int(kw.get("bar", 0)),
                "beat_offset": float(kw.get("beat_offset", 0.0)),
                "chord": kw.get("chord", ""),
                "scale_root": kw.get("scale_root", ""),
                "scale_name": kw.get("scale_name", ""),
                "chord_index_in_bar": int(kw.get("chord_index_in_bar", 0)),
                "chord_count_in_bar": int(kw.get("chord_count_in_bar", 1)),
            }
            form_bar = kw.get("form_bar")
            if form_bar is not None:
                payload["source_bar"] = int(form_bar.source_bar)
                if form_bar.section_label:
                    payload["section_label"] = form_bar.section_label
                if form_bar.ending:
                    payload["ending"] = form_bar.ending
            hub.publish(payload)
        except Exception as exc:  # noqa: BLE001
            log.debug("chord_change publish failed: %s", exc)

    return MasterClock(
        on_piano_on=piano_on,
        on_piano_off=piano_off,
        on_bass_on=bass_on,
        on_bass_off=bass_off,
        on_drum_on=drum_on,
        on_drum_off=drum_off,
        on_bar_start=on_bar_start,
        on_chord_change=on_chord_change,
        on_count_in=on_count_in,
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/play")
async def play(req: PlayRequest, request: Request) -> dict[str, Any]:
    # ----- Build the parsed bar list (and optional SongForm) -------------
    # Each "bar" is a list of ParsedChord (length 1-4). Multi-chord bars
    # let the master clock split the bar's beats so every chord plays
    # (ii-V's inside one bar, etc.).
    song_form: SongForm | None = None
    parsed_bars: list[list[ParsedChord]] = []
    if req.bars is not None:
        parsed_bars = _coerce_bars(req.bars)
        # Optional pre-parsed sections paired with bars.
        if req.sections:
            try:
                marks = [
                    SectionMark(
                        kind=s["kind"],
                        bar=int(s["bar"]),
                        value=s.get("value", ""),
                        repeats=int(s.get("repeats", 2)),
                    )
                    for s in req.sections
                ]
                bar_strings = [[pc.display for pc in bar] for bar in parsed_bars]
                song_form = SongForm(bar_strings, marks)
            except Exception as exc:  # noqa: BLE001
                log.debug("ignoring malformed sections: %s", exc)
                song_form = None
    elif req.chord_string:
        # Hand the raw iRealPro chord text to pyRealParser's own bar splitter
        # (via `parse_chord_string`). The v2 parser returns ``list[list[str]]``
        # so every chord in every multi-chord bar is preserved.
        from ..analysis.ireal import parse_chord_string
        try:
            bar_strings, _ts = parse_chord_string(req.chord_string)
        except Exception as exc:
            raise HTTPException(
                status_code=422,
                detail=f"Could not parse chord_string: {exc}",
            )
        sections = parse_irealpro_sections(req.chord_string)
        song_form = SongForm(bar_strings, sections)
        parsed_bars = _coerce_bars(bar_strings)
    elif req.chords is not None:
        parsed_flat = _coerce_chord_list(req.chords)
        parsed_bars = [[pc] for pc in parsed_flat]
        # Optional pre-parsed sections without a chord_string.
        if req.sections:
            try:
                marks = [
                    SectionMark(
                        kind=s["kind"],
                        bar=int(s["bar"]),
                        value=s.get("value", ""),
                        repeats=int(s.get("repeats", 2)),
                    )
                    for s in req.sections
                ]
                bar_strings = [[pc.display for pc in bar] for bar in parsed_bars]
                song_form = SongForm(bar_strings, marks)
            except Exception as exc:  # noqa: BLE001
                log.debug("ignoring malformed sections: %s", exc)
                song_form = None

    if not parsed_bars:
        raise HTTPException(status_code=422, detail="No parseable chords supplied")

    style_name = (req.style or "").strip().lower()
    if not style_name:
        style_name = style_for_ireal(req.ireal_style or "")
    # validate but don't reject - get_style falls back to swing
    if style_name not in STYLE_NAMES:
        style_name = style_for_ireal(style_name)

    voicing_name = (req.voicing_style or "").strip().lower()
    if voicing_name and voicing_name not in VOICING_STYLES:
        voicing_name = ""
    if not voicing_name:
        voicing_name = default_voicing_for_style(style_name)

    # Ensure soundfont + fluidsynth.
    try:
        _ensure_fluid()
        sf_status = "ready"
    except SoundfontMissing:
        if bool(getattr(request.app.state.midi_router, "has_target", False)):
            sf_status = "midi_only"
        else:
            return {
                "error": "soundfont_missing",
                "downloading": soundfont_loader.is_downloading(),
                "soundfont_dir": str(soundfont_loader.SOUNDFONT_DIR),
                "message": (
                    "Backing band needs a SoundFont. We've started a background "
                    "download of GeneralUser GS - try /play again in a moment."
                ),
            }
    # Build / replace clock
    clock: MasterClock | None = _state.get("clock")
    if clock is None:
        clock = _build_clock(request)
        _state["clock"] = clock

    ts = _parse_ts(req.time_signature)
    beats_per_bar = ts[0]

    await clock.start(
        bars=parsed_bars,
        bpm=req.bpm,
        beats_per_bar=beats_per_bar,
        style=style_name,
        song_form=song_form,
        voicing_style=voicing_name,
        transpose=int(req.transpose or 0),
        count_in_bars=int(req.count_in_bars or 0),
    )

    _state["last_play"] = req.model_dump()

    flat_chord_count = sum(len(bar) for bar in parsed_bars)
    return {
        "playing": True,
        "style": style_name,
        "voicing_style": voicing_name,
        "bpm": req.bpm,
        "time_signature": req.time_signature,
        "bar_count": len(parsed_bars),
        "chord_count": flat_chord_count,
        "transpose": int(req.transpose or 0),
        "count_in_bars": int(req.count_in_bars or 0),
        "soundfont": (
            str(_state["soundfont_path"])
            if _state.get("soundfont_path") else None
        ),
        "soundfont_status": sf_status,
        "audio_live": (
            isinstance(_state.get("fluid"), FluidSynthPlayer)
            and _state["fluid"].started
            and _state["fluid"]._driver_started  # type: ignore[attr-defined]
        ),
    }


@router.post("/stop")
async def stop(request: Request) -> dict[str, Any]:
    clock: MasterClock | None = _state.get("clock")
    if clock is not None:
        await clock.stop()
    fluid: FluidSynthPlayer | None = _state.get("fluid")
    if fluid is not None:
        try:
            fluid.all_notes_off()
        except Exception:
            pass
    # all-notes-off on the Nord too
    try:
        for channel in (0, 1, 9):
            request.app.state.midi_router.all_notes_off(channel=channel)
    except Exception:
        pass
    return {"playing": False}


@router.post("/tempo")
async def set_tempo(req: TempoRequest, request: Request) -> dict[str, Any]:
    clock: MasterClock | None = _state.get("clock")
    if clock is None or not clock.is_playing:
        return {"bpm": req.bpm, "playing": False}
    clock.set_bpm(req.bpm)
    return {"bpm": req.bpm, "playing": True, "applies_at": "next_bar"}


@router.post("/style")
async def set_style(req: StyleRequest, request: Request) -> dict[str, Any]:
    clock: MasterClock | None = _state.get("clock")
    name = (req.style or "swing").strip().lower()
    if name not in STYLE_NAMES:
        name = style_for_ireal(name)
    if clock is None or not clock.is_playing:
        return {"style": name, "playing": False}
    clock.set_style(name)
    return {"style": name, "playing": True, "applies_at": "next_bar"}


@router.post("/voicing")
async def set_voicing(req: VoicingRequest, request: Request) -> dict[str, Any]:
    clock: MasterClock | None = _state.get("clock")
    name = (req.style or "rootless_a").strip().lower()
    if name not in VOICING_STYLES:
        raise HTTPException(
            status_code=422,
            detail=f"unknown voicing style: {req.style!r}; pick one of {VOICING_STYLES}",
        )
    if clock is None or not clock.is_playing:
        return {"voicing_style": name, "playing": False}
    clock.set_voicing_style(name)
    return {"voicing_style": name, "playing": True, "applies_at": "next_bar"}


@router.post("/transpose")
async def set_transpose(req: TransposeRequest) -> dict[str, Any]:
    clock: MasterClock | None = _state.get("clock")
    semis = max(-12, min(12, int(req.semitones)))
    if clock is None or not clock.is_playing:
        return {"transpose": semis, "playing": False}
    clock.set_transpose(semis)
    return {"transpose": semis, "playing": True, "applies_at": "next_bar"}


@router.post("/mute")
async def set_mute(req: MuteRequest) -> dict[str, Any]:
    clock: MasterClock | None = _state.get("clock")
    if clock is not None:
        clock.set_mute(drums=req.drums, bass=req.bass, piano=req.piano)
        return {"mute": clock.mute, "playing": clock.is_playing}
    # No clock yet — echo back a fully-unmuted "ack" so the frontend can
    # set its local state and have it applied at the next /play.
    out = {"drums": False, "bass": False, "piano": False}
    if req.drums is not None:
        out["drums"] = bool(req.drums)
    if req.bass is not None:
        out["bass"] = bool(req.bass)
    if req.piano is not None:
        out["piano"] = bool(req.piano)
    return {"mute": out, "playing": False}


@router.post("/seek")
async def seek(req: SeekRequest) -> dict[str, Any]:
    clock: MasterClock | None = _state.get("clock")
    if clock is None or not clock.is_playing:
        return {"bar": int(req.bar), "playing": False}
    clock.seek(int(req.bar))
    return {"bar": int(req.bar), "playing": True, "applies_at": "next_bar"}


@router.get("/status")
async def status(request: Request) -> dict[str, Any]:
    clock: MasterClock | None = _state.get("clock")
    fluid: FluidSynthPlayer | None = _state.get("fluid")
    sf_path: Path | None = _state.get("soundfont_path") or soundfont_loader.soundfont_path()
    return {
        "playing": bool(clock and clock.is_playing),
        "bpm": clock.bpm if clock else None,
        "style": clock.style if clock else None,
        "current_voicing": clock.voicing if clock else None,
        "bar_idx": clock.bar_idx if clock else None,
        "transpose": clock.transpose if clock else 0,
        "mute": clock.mute if clock else {"drums": False, "bass": False, "piano": False},
        "soundfont": str(sf_path) if sf_path else None,
        "soundfont_downloading": soundfont_loader.is_downloading(),
        "available_styles": STYLE_NAMES,
        "available_voicings": VOICING_STYLES,
        "fluid_live": bool(fluid and fluid.started),
    }


# ---------------------------------------------------------------------------
# Lifespan hook (called from main.py)
# ---------------------------------------------------------------------------

async def shutdown() -> None:
    clock: MasterClock | None = _state.get("clock")
    if clock is not None:
        try:
            await clock.stop()
        except Exception:
            pass
    fluid: FluidSynthPlayer | None = _state.get("fluid")
    if fluid is not None:
        try:
            fluid.stop()
        except Exception:
            pass
    _state["clock"] = None
    _state["fluid"] = None


# silence "unused import" warning - get_style is exported for tests/debug
_ = get_style
