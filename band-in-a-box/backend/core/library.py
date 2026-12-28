"""Persistent library of saved ChatMIDI recordings.

Lives in `~/.config/NordLM/library/*.chatmidi.json` (or platform-equivalent).
Filenames are derived from a user-supplied title via a slug. The packet itself
is the standard ChatMIDI JSON (so individual files are LLM-ready too).
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path

import appdirs


_APP_NAME = "NordLM"
_APP_AUTHOR = "NordLM"


def _library_dir() -> Path:
    p = Path(appdirs.user_config_dir(_APP_NAME, _APP_AUTHOR)) / "library"
    p.mkdir(parents=True, exist_ok=True)
    return p


@dataclass(frozen=True)
class LibraryEntry:
    title: str
    filename: str          # basename
    path: Path
    saved_at: float        # unix timestamp
    bars: int
    bpm: int
    key_guess: str | None

    @property
    def display(self) -> str:
        bits = [self.title]
        if self.bpm:
            bits.append(f"{self.bpm}bpm")
        if self.bars:
            bits.append(f"{self.bars}bars")
        if self.key_guess:
            bits.append(self.key_guess)
        return " - ".join(bits)


def _slug(title: str) -> str:
    s = re.sub(r"[^\w\s-]", "", title.strip().lower())
    s = re.sub(r"[-\s]+", "-", s).strip("-")
    return s or "untitled"


def save_recording(title: str, packet: dict) -> LibraryEntry:
    """Persist a ChatMIDI packet under the given title.

    If a file with the same slug already exists, append a numeric suffix.
    """
    folder = _library_dir()
    base = _slug(title)
    name = f"{base}.chatmidi.json"
    i = 2
    while (folder / name).exists():
        name = f"{base}-{i}.chatmidi.json"
        i += 1
    # Inject a small library_meta block so the title survives in the JSON
    p = dict(packet)
    lib_meta = {
        "title": title,
        "saved_at": time.time(),
    }
    p["library_meta"] = lib_meta
    path = folder / name
    path.write_text(json.dumps(p, indent=2))
    return _entry_from(path, p)


def list_recordings() -> list[LibraryEntry]:
    """Return every saved recording, sorted by most recent first."""
    entries: list[LibraryEntry] = []
    for path in _library_dir().glob("*.chatmidi.json"):
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        entries.append(_entry_from(path, data))
    entries.sort(key=lambda e: -e.saved_at)
    return entries


def load_recording(filename: str) -> dict | None:
    path = _library_dir() / filename
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def delete_recording(filename: str) -> bool:
    path = _library_dir() / filename
    if not path.exists():
        return False
    try:
        path.unlink()
        return True
    except OSError:
        return False


def library_dir() -> Path:
    return _library_dir()


def _entry_from(path: Path, data: dict) -> LibraryEntry:
    lib = data.get("library_meta") or {}
    meta = data.get("meta") or {}
    title = lib.get("title") or path.stem.replace("-", " ").title()
    saved_at = float(lib.get("saved_at") or path.stat().st_mtime)
    return LibraryEntry(
        title=title,
        filename=path.name,
        path=path,
        saved_at=saved_at,
        bars=int(meta.get("duration_bars") or 0),
        bpm=int(meta.get("tempo_bpm") or 0),
        key_guess=meta.get("key_guess"),
    )
