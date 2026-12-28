"""MIDI port enumeration with Nord auto-detection."""
from __future__ import annotations

import mido


_NORD_KEYWORDS = ("nord", "grand", "stage", "electro", "piano 5")


def list_inputs() -> list[str]:
    try:
        return list(mido.get_input_names())
    except Exception:
        return []


def list_outputs() -> list[str]:
    try:
        return list(mido.get_output_names())
    except Exception:
        return []


def _score(name: str) -> int:
    n = name.lower()
    return sum(2 if kw in n else 0 for kw in _NORD_KEYWORDS)


def find_nord_input() -> str | None:
    ports = list_inputs()
    if not ports:
        return None
    ranked = sorted(ports, key=lambda p: -_score(p))
    if _score(ranked[0]) > 0:
        return ranked[0]
    return ports[0]


def find_nord_output() -> str | None:
    ports = list_outputs()
    if not ports:
        return None
    ranked = sorted(ports, key=lambda p: -_score(p))
    if _score(ranked[0]) > 0:
        return ranked[0]
    return ports[0]
