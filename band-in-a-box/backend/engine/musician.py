"""Each player as a musician of its own: its own dice, personality, mood and
memory, and an opinion it forms by reading the :class:`Stage`.

The band still agrees on one plan a bar (:class:`~backend.engine.style_reactive.Intent`).
Each :class:`Musician` then bends that plan its own way in :meth:`Musician.decide`,
from three things: who it is, the mood it is in, and what the others are doing or
whether they are there at all.

A neutral musician with everybody present changes nothing. That is proven note for
note by ``backend/tests/test_same_notes.py``, so whatever differs comes from a
personality somebody picked or a player somebody muted.
"""
from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Sequence

from . import conversation, interplay
from .harmony import harmony_of

if TYPE_CHECKING:
    from .style_reactive import BarContext, Intent, _FormBar

__all__ = ["NEUTRAL", "PERSONALITIES", "TRIOS", "Musician", "Personality", "Stage", "Trio", "family_of", "personality", "register"]

KICK = 36
PUSHES = (1.5, 3.5)              # the off-beats a bass and a kick drum meet on


@dataclass(frozen=True)
class Personality:
    """Who a musician is. All zeros is neutral."""
    name: str = "Neutral"
    about: str = "Plays the band's plan as it is."
    busyness: float = 0.0        # -0.5..0.5, plays less or more than the band agreed
    energy: float = 0.0          # -0.2..0.2, softer or harder
    risk: float = 0.0            # -1..1, plain and safe, or surprising notes and rhythms
    time_feel: float = 0.0       # ms behind the beat; negative is ahead
    register: int = 0            # semitones up or down
    patience: float = 0.5        # below 0.4 changes its mind often, above 0.6 seldom
    confidence: float = 0.0      # 0..0.9, how much it holds its own level when the band's moves
    moodiness: float = 0.0       # 0..1, how far its mood carries it over a tune
    listens_to: tuple[str, ...] = ()     # "bass", "drums": whose rhythm it answers
    # What it has to say (see ``conversation.py``); nought means it never does that.
    sings: float = 0.0           # 0..1, bass: answers him in his gaps with his own phrase
    holds: float = 0.0           # 0..1, bass: a phrase over one held note
    opens: float = 0.0           # -1..1, breaks the time up; below nought the bass walks sooner
    echoes: float = 0.0          # 0..1, drums: comps with the rhythm he just played
    over: float = 0.0            # 0..1, drums: comps in threes across the barline
    arc: float = 0.0             # 0..1, a slow rise and fall over many choruses


NEUTRAL = Personality()

# By kind of player. The ids are saved in settings.json: add, but do not rename.
PERSONALITIES: dict[str, dict[str, Personality]] = {
    "bass": {
        "neutral": NEUTRAL,
        "anchor": Personality("Anchor", "Plain and unhurried. Few notes, and they are the right ones.",
                              busyness=-0.25, risk=-0.7, time_feel=5, register=-3, patience=0.9, confidence=0.5),
        "driver": Personality("Driver", "On top of the beat, walks early and keeps pushing when you drop back.",
                              busyness=0.25, energy=0.06, risk=0.1, time_feel=-6, confidence=0.7, moodiness=0.4),
        "explorer": Personality("Explorer", "Roams high, slips between the chords and changes its mind.",
                                busyness=0.2, risk=0.9, register=5, patience=0.2, moodiness=0.7),
        "partner": Personality("Partner", "Listens to the drummer first and lands where the kick does.",
                               risk=0.1, confidence=0.2, moodiness=0.3, listens_to=("drums",)),
        "storyteller": Personality("Storyteller", "Deep and singing. Answers your phrases, holds one note under the changes, builds slowly.",
                                   busyness=-0.05, risk=0.3, time_feel=4, register=1, patience=0.7, confidence=0.3, moodiness=0.4,
                                   sings=0.8, holds=0.3, opens=0.3, arc=0.7),
        "conversationalist": Personality("Conversationalist", "A second voice rather than a floor. Breaks the time up and answers nearly everything.",
                                         busyness=0.05, risk=0.6, register=4, patience=0.35, confidence=0.1, moodiness=0.5,
                                         sings=0.95, holds=0.1, opens=0.8, arc=0.4),
        "engine": Personality("Engine", "Big quarter notes, right in the middle of the beat. Walks as soon as it can.",
                              busyness=0.15, energy=0.05, risk=-0.1, time_feel=-2, register=-1, confidence=0.4, moodiness=0.3,
                              sings=0.15, opens=-0.7, arc=0.3),
        "searcher": Personality("Searcher", "Long pedal notes and vamps, and a melody when you leave room.",
                                risk=0.4, register=2, patience=0.6, confidence=0.2, moodiness=0.6,
                                sings=0.6, holds=0.6, opens=0.2, arc=1.0),
    },
    "drums": {
        "neutral": NEUTRAL,
        "timekeeper": Personality("Timekeeper", "Steady and out of the way. Skips the small fills.",
                                  busyness=-0.3, risk=-0.8, confidence=0.6, patience=0.9),
        "firestarter": Personality("Firestarter", "Hits harder, fills longer and heats up when you do.",
                                   busyness=0.25, energy=0.1, risk=0.7, time_feel=-3, confidence=0.5, moodiness=0.8),
        "late-night": Personality("Late night", "Soft and behind the beat, with room around everything.",
                                  busyness=-0.15, energy=-0.12, risk=0.1, time_feel=9, patience=0.7, moodiness=0.3),
        "partner": Personality("Partner", "Listens to the bass and catches its pushes with the kick.",
                               risk=0.2, confidence=0.2, moodiness=0.3, listens_to=("bass",)),
        "colourist": Personality("Colourist", "Light and exact. Plays threes across the barline and picks up your rhythms.",
                                 busyness=0.05, energy=-0.04, risk=0.4, confidence=0.2, moodiness=0.4,
                                 opens=0.35, echoes=0.6, over=0.6, arc=0.7),
        "painter": Personality("Painter", "Suggests the time instead of playing it. Space, and cymbals that sing.",
                               busyness=-0.2, energy=-0.09, risk=0.3, time_feel=4, patience=0.4, moodiness=0.6,
                               opens=0.9, echoes=0.5, over=0.35, arc=0.4),
        "swinger": Personality("Swinger", "The ride cymbal does the talking: crisp, steady and on top of it.",
                               busyness=0.05, energy=0.03, risk=-0.2, time_feel=-2, confidence=0.4, moodiness=0.3,
                               echoes=0.3, arc=0.3),
        "wave": Personality("Wave", "Rolls under you in long swells, open at the bottom and thunder at the top.",
                            busyness=0.15, energy=0.04, risk=0.6, confidence=0.2, moodiness=0.8,
                            opens=0.55, echoes=0.5, over=0.45, arc=1.0),
    },
    "part": {
        "neutral": NEUTRAL,
        "sparse": Personality("Sparse", "A few chords, well placed.", busyness=-0.4, energy=-0.04, time_feel=4),
        "driving": Personality("Driving", "Busier and right on the front of the beat.",
                               busyness=0.35, energy=0.06, time_feel=-4, moodiness=0.4),
        "polite": Personality("Polite", "Softer, and stops for the drummer's fills.",
                              busyness=-0.1, energy=-0.08, time_feel=3, listens_to=("drums",)),
    },
}


@dataclass(frozen=True)
class Trio:
    """A bass player and a drummer who belong together. Written from what is generally said
    about these bands, not measured from their records, and not a copy of anybody's notes."""
    name: str
    about: str
    bass: str
    drums: str


TRIOS: dict[str, Trio] = {
    "mehldau": Trio("After Brad Mehldau's trio", "Three independent lines, threes over the barline, slow builds.", "storyteller", "colourist"),
    "evans": Trio("After Bill Evans's trio", "Nobody just keeps time. The bass answers you, the drums paint.", "conversationalist", "painter"),
    "peterson": Trio("After Oscar Peterson's trio", "Hard swing. The two of them are one machine.", "engine", "swinger"),
    "jarrett": Trio("After Keith Jarrett's trio", "Vamps, pedal notes and long waves that start from nothing.", "searcher", "wave"),
}


def register(id_: str, learned: dict) -> None:
    """A trio learned from records (``bandbox/study.py``) joins the ones above. Raises if
    it is not one; a trait this version does not know is left out."""
    if id_ in TRIOS and not id_.startswith("my-"):
        raise ValueError("that name is taken")
    known = Personality.__dataclass_fields__
    people = {}
    for kind in ("bass", "drums"):
        d = {k: v for k, v in learned[kind].items() if k in known}
        d["listens_to"] = tuple(x for x in d.get("listens_to", ()) if x in ("bass", "drums") and x != kind)
        for k, v in d.items():
            if k not in ("name", "about", "listens_to"):
                d[k] = int(v) if k == "register" else float(v)
        people[kind] = Personality(**d)
    for kind, who in people.items():
        PERSONALITIES[kind][id_] = who
    TRIOS[id_] = Trio(str(learned["name"]), str(learned["about"]), id_, id_)


def family_of(slot: str) -> str:
    return slot if slot in ("bass", "drums") else "part"


def personality(slot: str, name: str | None) -> Personality:
    return PERSONALITIES[family_of(slot)].get(name or "neutral", NEUTRAL)


def _clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


@dataclass
class Stage:
    """What everyone on the bandstand can see this bar: what the player is doing,
    where the tune is, the band's shared plan, who is there, and what each musician
    just played. Bass settles first, then drums, then the rest, so each can read
    the ones before it; for the ones after, there is the bar before. A bassist who
    listens to the drummer waits, and then the drums go first.
    """
    ctx: "BarContext"
    feel: Any                                    # the PlayerWindow reading (Feel)
    plan: "Intent"                               # the band's shared decision for the bar
    here: "_FormBar"
    after: "_FormBar"
    comp_density: float = 1.0                    # how thickly the comping parts play
    free_bass: bool = False                      # nobody chose the bass feel, so the bassist may
    absent: frozenset[str] = frozenset()         # slots switched off in the mixer
    before: dict[str, list] = field(default_factory=dict)      # slot -> what it played last bar
    played: dict[str, list] = field(default_factory=dict)      # slot -> what it plays this bar
    interplay: bool = False                      # do they play to each other? (experimental)
    roomy: bool = False                          # with interplay, in jazz: chords are comping, not the groove
    span: tuple[int, int] | None = None          # where his hands are, lowest and highest key; only with interplay
    taken: dict[str, tuple[int, int]] = field(default_factory=dict)      # with interplay: slot -> the keys it keeps to
    announced: dict[str, str] = field(default_factory=dict)    # slot -> "fill" | "solo" | "ending" ...
    said: conversation.Said = ()                 # his last phrase, if somebody here cares
    rests: float = 0.0                           # beats since he let go of it
    idea: Any = None                             # something the band has started by itself (ideas.Now)

    @property
    def bar_idx(self) -> int:
        return self.ctx.bar_idx

    def publish(self, slot: str, material: Sequence, announce: str = "") -> None:
        """A musician tells the stage what it plays this bar, and optionally what
        it is up to. Called after the material is made, so it never reorders anyone."""
        if self.interplay and slot in self.absent:
            return                               # nobody heard it
        self.played[slot] = list(material)
        if announce:
            self.announced[slot] = announce


class Musician:
    """One player: a slot, the engine that makes its notes, a personality, a mood
    and a short memory of what it has played."""

    def __init__(self, slot: str, player: Any, kind: str, personality: Personality | None = None,
                 rng: random.Random | None = None) -> None:
        self.slot = slot
        self.player = player                     # Bassist / Drummer / Comper / Percussionist
        self.kind = kind                         # "bass" | "drums" | "part"
        self.personality = personality or NEUTRAL
        self.rng = rng or random.Random()        # touch and timing; shared with the player's choices
        self.memory: deque = deque(maxlen=4)     # the last few bars it wrote
        self.mood = 0.0                          # -1 withdrawn .. 1 on fire
        self.now: "Intent | None" = None         # the plan as this musician plays it this bar
        self._dice = random.Random(self.rng.getstate()[1][0])    # its own: a mood must not reshuffle the notes
        self._heat: float | None = None
        self._feel = ""                          # bass: walk, broken or two
        self.moved: int | None = None            # chords: how far out of his way, with interplay
        self.saying = ""                         # this bar: "sing" | "hold" | "open" | "echo" | "over"
        self.idea: conversation.Said = ()        # the last phrase of his it took up
        self.told = 0                            # how often it has given that phrase back
        self.turns = 0                           # bars it has been answering (above 0) or must wait (below)
        self.held: tuple[int, int] | None = None     # (until bar, note) while holding one
        self.shape: tuple[int, tuple[float, ...]] | None = None    # (from bar, cymbal melody or ())

    # ----- making up its mind ---------------------------------------------------------

    def decide(self, stage: Stage) -> "Intent":
        """The musician's own version of the band's plan. Call it once a bar."""
        plan, who, self.saying = stage.plan, self.personality, ""
        alone = (self.kind == "bass" and "drums" in stage.absent) or (self.kind == "drums" and "bass" in stage.absent)
        if who == NEUTRAL and not alone:
            self._heat, self._feel = None, ""
            return plan
        self._drift(plan)
        lift = who.moodiness * self.mood + (0.75 if alone and self.kind == "bass" else 0.0)     # nobody to lean on: play more
        # A confident player gives way slowly, in both directions.
        was = plan.heat if self._heat is None else self._heat
        self._heat = plan.heat + who.confidence * (was - plan.heat)
        heat = _clip(self._heat + who.energy + 0.14 * lift, 0.12, 1.0)
        busy = plan.busy if self.kind == "part" else _clip(plan.busy + who.busyness + 0.2 * lift, 0.0, 1.0)
        if who.arc:
            wave = who.arc * conversation.arc(stage.bar_idx)
            heat = _clip(heat + 0.11 * wave, 0.12, 1.0)
            busy = busy if self.kind == "part" else _clip(busy + 0.12 * wave, 0.0, 1.0)
        mine = replace(plan, heat=heat, busy=busy, risk=who.risk, register=who.register, alone=alone)
        if self.kind == "bass":
            mine = self._as_bass(stage, mine, alone)
        elif self.kind == "drums":
            mine = self._as_drums(stage, mine)
        return mine

    def _drift(self, plan: "Intent") -> None:
        """Mood follows the music over a chorus or so, and wanders a little by itself."""
        self.mood = _clip(self.mood + 0.07 * (_clip(2.5 * (plan.heat - 0.55), -1, 1) - self.mood)
                          + self._dice.gauss(0, 0.05), -1, 1)

    def _as_bass(self, stage: Stage, it: "Intent", alone: bool) -> "Intent":
        who, bass = self.personality, it.bass
        if stage.free_bass and it.bass in ("walk", "broken", "two"):
            hold = 8 if who.patience > 0.6 else 2 if who.patience < 0.4 else 4
            if self._feel not in ("walk", "broken", "two") or it.since_start % hold == 0:
                self._feel = "walk" if it.busy > 0.55 + 0.3 * who.opens else "broken" if it.busy > 0.28 else "two"
            bass = self._feel
            if alone and bass == "broken":       # no drummer: somebody has to say where the beat is
                bass = "walk"
            if who.holds and self._holding(stage, it):
                bass, it, self.saying = "pedal", replace(it, held=self.held[1]), "hold"
        hits, locks = it.hits, ()
        if "drums" in who.listens_to and "drums" not in stage.absent:
            strokes = stage.played.get("drums") or stage.before.get("drums", ())
            locks = tuple(sorted({s.beat for s in strokes if s.key == KICK and s.velocity >= 30}))
            hits = tuple(sorted({*hits, *(q for q in locks if q in PUSHES)}))
        return replace(it, bass=bass, hits=hits, locks=locks)

    def _as_drums(self, stage: Stage, it: "Intent") -> "Intent":
        who, fill, length, hits = self.personality, it.fill, it.fill_length, it.hits
        if fill == "phrase" and who.risk < 0 and self._dice.random() < -who.risk:
            fill, length = "", 0.0
        elif fill and who.risk > 0 and self._dice.random() < who.risk:
            length = {1.0: 1.5, 1.5: 2.5}.get(length, length)
        if "bass" in who.listens_to and "bass" not in stage.absent and it.drums != "none":
            pushes = {n[0] for n in stage.played.get("bass", ()) if n[0] in PUSHES and n[3] >= 4}
            hits = tuple(sorted({*hits, *pushes}))
        it = replace(it, fill=fill, fill_length=length, hits=hits)
        if stage.ctx.beats_per_bar not in (3, 4) or it.solo or it.drums not in ("ride", "brushes"):
            return it
        bpb = stage.ctx.beats_per_bar
        fresh = len(stage.said) >= 3 and stage.rests < 6 and stage.said != self.idea
        if who.echoes and fresh and self._dice.random() < who.echoes:
            self.idea, self.saying = stage.said, "echo"
            return replace(it, cell=conversation.rhythm(stage.said, bpb))
        if bpb == 4 and who.over and stage.bar_idx % 4 == 0 and self._dice.random() < who.over:
            self.saying = "over"
            return replace(it, cell=self._dice.choice(conversation.OVER))
        return it

    def _holding(self, stage: Stage, it: "Intent") -> bool:
        """Is this bar over a held note? Begins with a phrase, ends when the chords no longer allow it."""
        ctx, bar = stage.ctx, stage.bar_idx
        if self.held is not None and (bar >= self.held[0] or it.ending or not conversation.fits(self.held[1], ctx.chords)):
            self.held = None
        elif self.held is None and it.since_start % 8 == 0 and stage.here.left >= conversation.HELD_BARS and ctx.beats_per_bar in (3, 4) \
                and it.heat < 0.85 and stage.rests < conversation.ROOM and self._dice.random() < self.personality.holds:
            pc = harmony_of(ctx.chords[0]).bass
            coming = [c for chords, _ in ctx.ahead for c in chords] or ([ctx.next_chord] if ctx.next_chord else [])
            if conversation.fits(pc, [*ctx.chords, *coming]):
                self.held = (bar + conversation.HELD_BARS, pc)
        return self.held is not None

    def _answers(self, stage: Stage, it: "Intent") -> bool:
        """Does the bass take the word this bar?"""
        plan = stage.plan
        if stage.ctx.beats_per_bar not in (3, 4) or plan.ending or plan.solo or plan.fill or it.bass not in ("walk", "broken", "two") \
                or stage.rests < conversation.ROOM or stage.announced.get("drums") in ("section", "phrase"):
            self.turns = min(0, self.turns + 1) if self.turns < 0 else -1 if self.turns else 0
            return False
        if len(stage.said) >= 3:
            if stage.said != self.idea:          # he has said something new: no waiting
                self.idea, self.turns, self.told = stage.said, 0, 0
        if len(self.idea) < 3:
            return False
        if self.turns < 0:                       # said enough: some time in between
            self.turns += 1
            return False
        if self.turns >= 2 or self._dice.random() >= self.personality.sings * max(0.35, 0.88 ** self.told):
            self.turns = -2
            return False
        self.turns += 1
        return True

    # ----- playing --------------------------------------------------------------------

    def play(self, stage: Stage) -> list:
        """The bar's raw material (bass notes, drum strokes or comp cues). The band
        turns it into timed events; this only chooses what to play."""
        self.now = stage.plan                    # if deciding goes wrong, there is still a plan
        it = self.now = self.decide(stage)
        p = self.player
        if self.kind == "bass":
            notes = p.play(stage.ctx, it)
            if self.personality.sings and self._answers(stage, it):
                sung = conversation.sing(p, stage.ctx, notes, self.idea, self._dice, self.told)
                if sung is not notes:
                    self.saying, notes, self.told = "sing", sung, self.told + 1
            return interplay.bass_after(notes, stage) if stage.interplay else notes
        if self.kind == "drums":
            if it.solo:
                his: list[float] = []
                if stage.interplay and stage.said and stage.rests < 2 * stage.ctx.beats_per_bar:
                    his = [q for q in conversation.rhythm(stage.said, stage.ctx.beats_per_bar) if q < stage.ctx.beats_per_bar]
                return p.solo(stage.ctx, it, *it.solo, his) if len(his) >= 3 else p.solo(stage.ctx, it, *it.solo)      # begin with what he just said
            strokes = p.play(stage.ctx, it)
            if self.personality != NEUTRAL and getattr(stage.ctx, "beats_per_bar", 4) == 3:
                strokes = conversation.waltz_time(strokes)
            strokes = self._opened(stage, it, strokes) if self.personality.opens > 0 else strokes
            return interplay.kick_after(strokes, stage, it.heat, hasattr(p, "groove")) if stage.interplay else strokes
        if stage.interplay:
            it = interplay.shifted(it, interplay.place(self, stage))
        who = self.personality
        density = stage.comp_density * max(0.2, 1 + 1.2 * who.busyness + 0.4 * who.moodiness * self.mood)
        cues = p.play(stage.ctx, it, density)
        if "drums" in who.listens_to and stage.announced.get("drums") in ("section", "phrase") and "drums" not in stage.absent:
            starts = min((s.beat for s in stage.played.get("drums", ()) if s.layer == "fill"), default=99.0)
            cues = [c._replace(length=min(c.length, max(0.1, starts - c.beat))) for c in cues if c.beat < starts - 0.01]
        return interplay.comp_after(cues, stage, self) if stage.interplay else cues

    def _opened(self, stage: Stage, it: "Intent", strokes: list) -> list:
        bpb = stage.ctx.beats_per_bar
        if bpb not in (3, 4) or it.fill or it.driving and it.drums == "brushes" or it.drums not in ("ride", "brushes"):
            self.shape = None
            return strokes
        bar = stage.bar_idx
        if self.shape is None or not 0 <= bar - self.shape[0] < 2:
            self.shape = (bar, self._dice.choice(conversation.OPEN_TIME) if self._dice.random() < self.personality.opens else ())
        if not self.shape[1]:
            return strokes
        self.saying = self.saying or "open"
        return conversation.open_time(strokes, self.shape[1], bar - self.shape[0], bpb)

    def ending(self, stage: Stage) -> list:
        """The last bar of the tune."""
        it = self.now = self.decide(stage)
        if self.kind == "drums":
            return self.player.ending(it.heat)
        return self.player.ending(stage.ctx, it)

    def remember(self, stage: Stage, material: Sequence, announce: str = "") -> None:
        """Keep this bar in the musician's own memory and show it on the stage."""
        self.memory.append((stage.bar_idx, list(material)))
        stage.publish(self.slot, material, announce)

    def forget(self) -> None:
        """The tune jumped: what was just played no longer leads anywhere."""
        self.memory.clear()
        self._heat, self._feel, self.moved = None, "", None
        self.idea, self.told, self.turns, self.held, self.shape = (), 0, 0, None, None
