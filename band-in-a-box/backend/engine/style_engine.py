"""Style dispatch: name → ``events_for_bar`` callable.

Also provides :func:`style_for_ireal` which converts an iRealPro ``style``
field (e.g. "Medium Swing", "Bossa Nova") into one of our internal style
names. The mapping is deliberately permissive - unknown strings fall back
to "swing" so the player never refuses to start.
"""
from __future__ import annotations

from types import ModuleType
from typing import Callable, Iterable

from . import (
    style_ballad,
    style_bossa,
    style_funk,
    style_latin,
    style_swing,
    style_uptempo,
    style_waltz,
)
from .style_base import StyleEvent
from .voicings import VOICING_STYLES, get_voicing
from ..analysis.changes import ParsedChord


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

EventsForBar = Callable[
    [int, ParsedChord, int, int, "ParsedChord | None", str],
    Iterable[StyleEvent],
]


_REGISTRY: dict[str, ModuleType] = {
    "swing":   style_swing,
    "bossa":   style_bossa,
    "latin":   style_latin,
    "funk":    style_funk,
    "ballad":  style_ballad,
    "uptempo": style_uptempo,
    "waltz":   style_waltz,
}

STYLE_NAMES: list[str] = list(_REGISTRY.keys())

# Style → preferred default voicing. The wiring task asked for ballad to
# default to drop-2 and funk to quartal; everything else uses rootless_a
# (which auto-alternates A/B per bar via :func:`voicing_for_bar`).
DEFAULT_VOICING_FOR_STYLE: dict[str, str] = {
    "swing":   "rootless_a",
    "bossa":   "rootless_a",
    "latin":   "rootless_a",
    "funk":    "quartal",
    "ballad":  "drop_2",
    "uptempo": "rootless_a",
    "waltz":   "rootless_a",
}


def get_style(name: str) -> ModuleType:
    """Return the module providing :func:`events_for_bar` for ``name``.

    Falls back to swing for unknown names so live updates don't crash.
    """
    key = (name or "swing").strip().lower()
    return _REGISTRY.get(key, style_swing)


def default_voicing_for_style(style_name: str) -> str:
    """Return the recommended voicing for ``style_name``."""
    key = (style_name or "swing").strip().lower()
    return DEFAULT_VOICING_FOR_STYLE.get(key, "rootless_a")


def events_for_bar(
    name: str,
    bar_idx: int,
    chord: ParsedChord,
    beats_per_bar: int,
    bpm: int,
    next_chord: ParsedChord | None = None,
    voicing_style: str | None = None,
    *,
    include_drums: bool = True,
) -> list[StyleEvent]:
    """Convenience: dispatch by name and return the list."""
    mod = get_style(name)
    vs = voicing_style or default_voicing_for_style(name)
    return list(mod.events_for_bar(
        bar_idx, chord, beats_per_bar, bpm, next_chord, vs,
        include_drums=include_drums,
    ))


# ---------------------------------------------------------------------------
# iRealPro style-string mapping
# ---------------------------------------------------------------------------

# Order matters: more specific keywords first.
_IREAL_RULES: list[tuple[tuple[str, ...], str]] = [
    (("up tempo swing", "up-tempo swing", "uptempo", "fast swing"), "uptempo"),
    (("waltz", "jazz waltz", "3/4"), "waltz"),
    (("bossa", "samba"), "bossa"),
    (("latin", "afro-cuban", "afro cuban", "salsa", "mambo"), "latin"),
    (("funk", "soul"), "funk"),
    (("ballad", "slow"), "ballad"),
    (("swing", "medium swing", "medium up swing", "shuffle"), "swing"),
]


def style_for_ireal(style_string: str) -> str:
    """Map an iRealPro ``style`` field to one of our internal style names."""
    if not style_string:
        return "swing"
    s = style_string.strip().lower()
    for keys, name in _IREAL_RULES:
        for key in keys:
            if key in s:
                return name
    return "swing"


__all__ = [
    "STYLE_NAMES",
    "VOICING_STYLES",
    "get_style",
    "get_voicing",
    "default_voicing_for_style",
    "events_for_bar",
    "style_for_ireal",
]
