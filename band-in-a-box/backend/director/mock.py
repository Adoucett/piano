"""The summary that goes to a director, the direction that comes back, and a
plain rule-based mock that stands in for a language model.

Both messages are JSON-serialisable and every number that comes back is clamped
to a safe range, so a confused (or, one day, hallucinating) director can never
ask for anything out of bounds. Each direction carries the bars it is good for;
outside them it simply expires.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

INTENTS = ("lay_back", "steady", "build_toward_climax", "cool_down")


def clamp(x: Any, lo: float = 0.0, hi: float = 1.0) -> float:
    try:
        return max(lo, min(hi, float(x)))
    except (TypeError, ValueError):
        return lo


@dataclass(frozen=True)
class Summary:
    """What the music looks like right now, built by the analysis the band already does."""
    bar: int = 0
    tempo: int = 120
    style: str = ""
    chorus: int = 1
    form_left: int = 8               # bars until the section ends
    energy: float = 0.5              # 0..1, how hard the pianist is playing
    density: str = "steady"          # "rising" | "falling" | "steady"
    register: str = "middle"         # "low" | "middle" | "upper"
    motif_id: int = 0                # a recurring idea, or 0 for none
    last_8_bars: str = "steady"

    @classmethod
    def from_dict(cls, d: dict) -> "Summary":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Direction:
    """A bounded wish for the next few bars. The band may honour it; it never has to."""
    valid_from_bar: int
    expires_after_bar: int
    intent: str = "steady"
    bass_density: float = 0.5
    bass_ornament: float = 0.2
    drums_energy: float = 0.5
    comp_density: float = 0.5
    avoid_player_register: bool = False
    motif_reference: int = 0

    def active_at(self, bar: int) -> bool:
        return self.valid_from_bar <= bar <= self.expires_after_bar

    def as_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Direction":
        """Build from untrusted JSON: clamp every number, keep only known intents."""
        return cls(
            valid_from_bar=int(d.get("valid_from_bar", 0)),
            expires_after_bar=int(d.get("expires_after_bar", 0)),
            intent=d["intent"] if d.get("intent") in INTENTS else "steady",
            bass_density=clamp(d.get("bass_density", 0.5)),
            bass_ornament=clamp(d.get("bass_ornament", 0.2)),
            drums_energy=clamp(d.get("drums_energy", 0.5)),
            comp_density=clamp(d.get("comp_density", 0.5)),
            avoid_player_register=bool(d.get("avoid_player_register", False)),
            motif_reference=max(0, int(d.get("motif_reference", 0))),
        )


def decide(summary: Summary, horizon: int = 8) -> Direction:
    """A plain, deterministic director: shape the next phrase from how he plays now.
    The same summary always gives the same direction, so a replay is reproducible."""
    s = summary
    start = s.bar + 1
    end = start + min(horizon, max(1, s.form_left)) - 1
    near_section_end = s.form_left <= 2
    if s.density == "rising" or s.energy > 0.7 or near_section_end:
        intent, bass_d, bass_o, drums_e, comp_d = "build_toward_climax", 0.8, 0.35, clamp(0.6 + 0.3 * s.energy), 0.2
    elif s.density == "falling" or s.energy < 0.3:
        intent, bass_d, bass_o, drums_e, comp_d = "cool_down", 0.4, 0.15, 0.35, 0.5
    else:
        intent, bass_d, bass_o, drums_e, comp_d = "steady", 0.6, 0.2, 0.5, 0.5
    return Direction(
        valid_from_bar=start,
        expires_after_bar=end,
        intent=intent,
        bass_density=bass_d,
        bass_ornament=bass_o,
        drums_energy=drums_e,
        comp_density=comp_d,
        avoid_player_register=s.register in ("middle", "upper") and s.energy > 0.6,
        motif_reference=s.motif_id,
    )


__all__ = ["Direction", "INTENTS", "Summary", "clamp", "decide"]
