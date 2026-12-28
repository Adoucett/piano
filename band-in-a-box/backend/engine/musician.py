"""Each player as a musician of its own: its own personality, memory, and an
opinion it forms by reading the :class:`Stage`.

This is step one of the handoff's first wish: a seam, not a change. Every
:class:`Musician` here is neutral, so :meth:`Musician.decide` hands back the
band's shared plan untouched and :meth:`Musician.play` plays exactly what the
underlying :class:`~backend.engine.bassist.Bassist`,
:class:`~backend.engine.drummer.Drummer` or groove player would have. Proved by
``backend/tests/test_same_notes.py``: the band sounds note-for-note as before.

The next step gives each musician its own random source and lets personalities
differ; the band's output is meant to change then, and will be judged by ear.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Sequence

if TYPE_CHECKING:
    from .style_reactive import BarContext, Intent, _FormBar

__all__ = ["Personality", "Stage", "Musician"]


@dataclass(frozen=True)
class Personality:
    """Who a musician is. Neutral here and read by nothing yet; the next step
    gives each field teeth and a knob on the page.

    ``confidence`` how much it leads; ``listens_to`` whose playing moves it, by
    slot; ``busyness`` and ``risk`` how much and how far out it plays; ``time_feel``
    ms ahead (negative) or behind (positive) the beat; ``register`` a nudge up or
    down in pitch; ``patience`` how long it keeps an idea; ``motif_memory`` how far
    back it recalls one.
    """
    name: str = "neutral"
    confidence: float = 0.5
    listens_to: tuple[str, ...] = ()
    busyness: float = 0.0
    risk: float = 0.0
    time_feel: float = 0.0
    register: float = 0.0
    patience: float = 0.5
    motif_memory: int = 0


@dataclass
class Stage:
    """What everyone on the bandstand can see this bar: what the player is doing,
    where the tune is, the band's shared plan, and what each musician just played
    or is about to do. Bass and drums settle first, so the rest can read them.

    Holds no randomness and changes no timing: a musician reading the stage must
    not alter what another has already published.
    """
    ctx: "BarContext"
    feel: Any                                    # the PlayerWindow reading (Feel)
    plan: "Intent"                               # the band's shared decision for the bar
    here: "_FormBar"
    after: "_FormBar"
    comp_density: float = 1.0                    # how thickly the comping parts play
    played: dict[str, list] = field(default_factory=dict)      # slot -> recent bars it wrote
    announced: dict[str, str] = field(default_factory=dict)    # slot -> "fill" | "build" | "drop" | ...

    @property
    def bar_idx(self) -> int:
        return self.ctx.bar_idx

    def publish(self, slot: str, material: Sequence, announce: str = "") -> None:
        """A musician tells the stage what it played this bar, and optionally what
        it is up to. Called after the material is made, so it never reorders anyone."""
        self.played[slot] = list(material)
        if announce:
            self.announced[slot] = announce


class Musician:
    """One player: a slot, the engine that makes its notes, a personality, and a
    short memory of what it has played. Neutral by default, so it is a pass-through
    to the underlying engine and the band sounds exactly as it did.
    """

    def __init__(self, slot: str, player: Any, kind: str, personality: Personality | None = None) -> None:
        self.slot = slot
        self.player = player                     # Bassist / Drummer / Comper / Percussionist
        self.kind = kind                         # "bass" | "drums" | "part"
        self.personality = personality or Personality()
        self.memory: deque = deque(maxlen=4)     # the last few bars it wrote

    def decide(self, stage: Stage) -> "Intent":
        """The musician's own reading of the bar. Neutral: the band's plan, as is.
        The next step will let personality and the stage bend this per musician."""
        return stage.plan

    def play(self, stage: Stage) -> list:
        """The bar's raw material (bass notes, drum strokes or comp cues). The band
        turns it into timed events; this only chooses what to play."""
        it = self.decide(stage)
        p = self.player
        if self.kind == "bass":
            return p.play(stage.ctx, it)
        if self.kind == "drums":
            if it.solo:
                return p.solo(stage.ctx, it, *it.solo)
            return p.play(stage.ctx, it)
        return p.play(stage.ctx, it, stage.comp_density)

    def ending(self, stage: Stage) -> list:
        """The last bar of the tune."""
        it = self.decide(stage)
        if self.kind == "drums":
            return self.player.ending(it.heat)
        return self.player.ending(stage.ctx, it)

    def remember(self, stage: Stage, material: Sequence, announce: str = "") -> None:
        """Keep this bar in the musician's own memory and show it on the stage."""
        self.memory.append((stage.bar_idx, list(material)))
        stage.publish(self.slot, material, announce)
