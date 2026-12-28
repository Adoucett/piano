"""Persisted user preferences."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import appdirs


_APP_NAME = "NordLM"
_APP_AUTHOR = "NordLM"


def _config_path() -> Path:
    p = Path(appdirs.user_config_dir(_APP_NAME, _APP_AUTHOR))
    p.mkdir(parents=True, exist_ok=True)
    return p / "config.json"


@dataclass
class Config:
    midi_in_port: str | None = None
    midi_out_port: str | None = None
    soundfont_path: str | None = None
    last_bpm: int = 92
    last_quant: str = "1/16"
    last_time_signature: str = "4/4"
    # Semitone offset applied at the Nord (or upstream device). When set,
    # incoming MIDI gets `-transpose` applied so the app stores concert pitch,
    # and outgoing MIDI gets `+transpose` so audio matches the player's
    # transposed keyboard.
    transpose_semitones: int = 0
    # Metronome click - sound preset and volume (0-100).
    click_sound: str = "Beep"
    click_volume: int = 40
    prompt_preamble: str = (
        "Here's a passage I just played on piano in ChatMIDI format "
        "(if you don't know the format, see SYSTEM_PROMPT.md from this project for the full spec; "
        "TL;DR: `meta` = tempo/key, `chords` = harmony, `melody` = top line, `abc` = standard ABC "
        "notation, `raw_events` = exact MIDI). "
        "Please tell me what you hear and feel free to reply with a short ChatMIDI JSON or ABC "
        "passage I can paste back to hear on the piano."
    )
    saved_preambles: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls) -> "Config":
        path = _config_path()
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            return cls()
        cfg = cls()
        for k, v in data.items():
            if hasattr(cfg, k):
                setattr(cfg, k, v)
        return cfg

    def save(self) -> None:
        path = _config_path()
        path.write_text(json.dumps(asdict(self), indent=2))
