"""The band that follows the player: one shared plan a bar, and musicians who
each play it their own way (:mod:`backend.engine.musician`).

It works at three speeds:

- **A bar ahead.** Just before each barline :meth:`ReactiveBand.bar_events` reads
  the player (:class:`PlayerWindow`), decides what the bar is about
  (:class:`Intent`), and has :class:`Bassist` and :class:`Drummer` play it.
  All start from the same plan, and it knows the form: sections, choruses, phrase ends.
- **Inside the bar.** :meth:`checkpoint` runs twice a beat: space gets an answer
  in the player's own rhythm, and an answer stops when the player comes back in.
  :meth:`shape` sees each note right before it is sent and matches its loudness
  to how the player is playing at that moment.
- **At once.** :meth:`react` catches a strong accent with the kick as it is struck.

Unlike the other style modules this is an object, because it has state. Hand it
to the clock with ``MasterClock(styles={"reactive": band}, player=window)``.
"""
from __future__ import annotations

import copy
import logging
import math
import random
from dataclasses import dataclass, replace
from statistics import median
from typing import TYPE_CHECKING, Callable, Mapping, Sequence

from ..analysis.changes import ParsedChord
from .bassist import HIGH, LOW, Bassist
from .chord_follower import ChordFollower, retuned
from .drummer import CRASH, KICK, KIT, SWIRL, Drummer, Stroke
from .groove import HATS, Cue, GrooveBassist, GrooveDrummer, player_for
from .harmony import harmony_of
from .motifs import MotifMemory
from . import conversation, ideas, interplay
from .musician import NEUTRAL, Musician, Personality, Stage
from .player_window import Attack, Feel, PlayerWindow
from .style_base import StyleEvent, ms_per_beat

if TYPE_CHECKING:
    from .genres import Genre

__all__ = ["BASS_FEELS", "DRUM_FEELS", "HIGH", "KIT", "LOW", "SWIRL", "BandEvent", "BarContext",
           "BarHint", "Intent", "ReactiveBand", "Tweaks"]

log = logging.getLogger(__name__)

BASS_FEELS = ("auto", "two", "walk", "pedal", "none")
DRUM_FEELS = ("auto", "brushes", "ride", "hats", "none")

CLOSER = 0.75                    # the same, when they play to each other
FOLLOW = 0.45                    # how much of a sudden change in his touch a note takes on
LAYER_FOLLOW = {"swirl": 0.3, "ghost": 0.5}
REACT_EVERY = 1.5                # beats between caught accents
ACCENT, BIG_ACCENT = 1.6, 2.4    # spreads above his usual touch: gets a kick, gets a crash too


@dataclass
class Tweaks:
    """What the player can turn while the band plays. Read afresh every bar;
    left alone, the band plays as if there were no knobs at all."""
    energy: float = 0.0          # -0.4..0.4, harder or softer than they would
    busy: float = 0.0            # -0.5..0.5, more or fewer notes
    follow: float = 1.0          # 0 ignores the player, 1 normal, 2 hangs on every note
    fills: float = 1.0           # 0 none .. 2 often
    answers: float = 1.0         # 0 none .. 2 often
    accents: float = 1.0         # 0 none .. 2 on the slightest accent
    chords: float = 1.0          # 0.3 sparse .. 1.7 dense comping
    loose: float = 1.0           # 0 machine .. 2.5 late night
    lay_back: float = 0.0        # ms behind the beat; negative pushes
    swing: float | None = None   # None follows the player
    bass: str = "auto"
    drums: str = "auto"
    trade: int = 0               # bars each when trading with the drums; 0 = no trading
    interplay: bool = False      # the musicians play to each other (experimental)
    follow_chords: bool = False  # Jam Mode: play the chords he plays, not the chart (experimental)
    free: bool = False           # ... with no chart at all: every chord is his (needs follow_chords)
    motifs: bool = False         # bring back a rhythmic idea he keeps returning to (experimental)
    idea: tuple = ()             # something the band starts by itself for some bars (see ideas.py)
    drive: bool = False          # shape the tune themselves instead of waiting for the player


@dataclass(frozen=True)
class BandEvent(StyleEvent):
    layer: str = ""


@dataclass(frozen=True)
class BarHint:
    """What the chart asks for in one bar. ``auto`` leaves the choice to the band."""
    section: str = ""
    start: bool = False          # first bar of a section
    bass: str = "auto"
    drums: str = "auto"
    lift: float = 0.0
    home: ParsedChord | None = None     # what to end on, if the tune ends here


@dataclass(frozen=True)
class BarContext:
    """Everything the clock knows about the bar it wants."""
    bar_idx: int
    chords: Sequence[ParsedChord]
    splits: Sequence[int]        # beats per chord
    next_chord: ParsedChord | None
    beats_per_bar: int
    bpm: float
    form_pos: int                # position in the form
    start_beat: float            # beats since playback began, on the player window's scale
    ahead: Sequence[tuple[Sequence[ParsedChord], Sequence[int]]] = ()   # the bars after this one
    last: bool = False           # nothing follows: play an ending


@dataclass(frozen=True)
class Intent:
    """What the band agreed on for a bar (also shown to the user, and checked by tests)."""
    bar_idx: int
    feel: Feel
    heat: float                  # 0..1, how hard the band plays
    busy: float                  # 0..1, how much it plays
    swing: float
    bass: str                    # walk, broken, two, pedal, none
    drums: str                   # brushes, ride, hats, none
    fill: str = ""               # "", section, phrase
    fill_length: float = 0.0
    hits: tuple[float, ...] = ()
    driving: bool = False        # brushes: running eighths instead of the jazz pattern
    section_start: bool = False
    chorus_start: bool = False
    phrase_end: bool = False
    since_start: int = 0         # bars since the section began
    low_hand: float = 0.0
    his_spots: frozenset[float] = frozenset()   # eighths he used in the last two bars (0..8)
    next_plays_bass: bool = True
    ending: bool = False
    solo: tuple[int, int] | None = None     # (bar, of how many) of a drum solo
    # Set by a musician bending the plan for itself, never by the band:
    risk: float = 0.0            # -1..1
    register: int = 0            # semitones
    alone: bool = False          # its partner, bass or drums, is switched off
    locks: tuple[float, ...] = ()    # kicks a bassist wants to land on
    heard: str = ""              # Jam Mode: the chord the band hears him play, for the page
    held: int | None = None      # bass: the one note it holds under the changes
    cell: tuple[float, ...] = () # drums: a comping idea over two bars, chosen for a reason
    idea: str = ""               # what the band has started by itself, if anything
    motif: tuple[float, ...] = ()    # a recalled rhythmic idea's eighth positions, if any


@dataclass(frozen=True)
class _FormBar:
    hint: BarHint
    since: int                   # bars since the section began
    left: int                    # bars until the next one, 1 = last bar


def _clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _lay_out(hints: Sequence[BarHint]) -> list[_FormBar]:
    """Where each bar sits in its section. Forms shorter than eight bars are
    looped up to eight or more, so a vamp is not one section change after another."""
    n = max(1, len(hints))
    hints = list(hints) or [BarHint()]
    tiled = [hints[i % n] if i < n else replace(hints[i % n], start=False) for i in range(n * -(-8 // n))]
    starts = [i for i, h in enumerate(tiled) if h.start or i == 0] + [len(tiled)]
    return [_FormBar(tiled[i], i - a, z - i) for a, z in zip(starts, starts[1:]) for i in range(a, z)]


class ReactiveBand:
    lookahead_beats = 0.9        # write the next bar this long before its barline
    checkpoint_beats = (0.4, 0.9)    # look again at these points of every beat

    def __init__(
        self,
        player: PlayerWindow,
        hints: Sequence[BarHint] | None = None,
        *,
        seed: int | None = None,
        swing: float | None = None,  # until the player has shown one; None = what suits the tempo
        on_bar: Callable[[Intent], None] | None = None,
        genre: "Genre | None" = None,    # None: the jazz trio this was built for
        tweaks: Tweaks | None = None,
        chorus: int | None = None,       # bars in a chorus, if the chart holds several
        personalities: Mapping[str, Personality] | None = None,     # by slot; anyone not named is neutral
        present: Callable[[str], bool] = lambda slot: True,         # is this slot switched on in the mixer?
    ) -> None:
        self.player = player
        self.genre, self.tweaks, self.chorus = genre, tweaks or Tweaks(), chorus
        self.hints = list(hints or [])
        self.on_bar = on_bar
        self.personalities = dict(personalities or {})
        self.present = present
        self._default_swing = swing
        self._seed = seed
        self._follower = ChordFollower()    # Jam Mode: the chords he plays; used only when following
        self._ear = self._follower.ear
        self._motifs = MotifMemory()     # a memory of his rhythmic ideas; used only when remembering
        self.reset()

    def hear(self, ev: dict) -> None:
        """A piano event, for Jam Mode. Does nothing unless following his chords, so
        with the switch off this costs nothing and the band plays exactly as before."""
        if self.tweaks.follow_chords:
            self._ear.feed(ev)

    def reset(self) -> None:
        self._follower.reset()
        self.said: list = []                      # his latest phrase, for whoever wants to use it
        self.rests = 99.0
        self._sheet: dict[int, list[tuple[float, ParsedChord]]] = {}     # Jam Mode: bar -> what it was written on
        self._motifs.reset()
        self._rng = random.Random(self._seed)
        self._hired = 0
        self.musicians: list[Musician] = []
        self._lately: dict[str, list] = {}    # slot -> what it played last bar
        self._form = _lay_out(self.hints)
        self._hire()
        self._swing = self._default_swing
        self._last_bar = -1
        self._heat = 0.5
        self._busy = 0.4
        self._bass_feel = "two"
        self._riding = self._driving = False
        self._last_fill = -9
        self._last_answer = -99.0
        self._quiet_bars = 0
        self._played = False                  # has the player come in yet?
        self._expected: dict[int, float | None] = {}    # bar -> loudness it was written for
        self._intents: dict[int, Intent] = {}
        self._starts: dict[int, tuple[float, int, float]] = {}
        self._answering: tuple[float, float, float] | None = None   # decided at, from, until (beats)
        self._answer_id = 0
        self._last_react = self._last_crash = self._last_kick = -99.0

    def _dice(self, slot: str) -> random.Random:
        """Every musician rolls its own, so changing one leaves the others' choices alone."""
        return random.Random(None if self._seed is None else f"{self._seed}/{self._hired}/{slot}")

    def _hire(self) -> None:
        g, moods = self.genre, {m.slot: m.mood for m in self.musicians}
        self._hired += 1
        bass, drums = self._dice("bass"), self._dice("drums")
        self._bassist = GrooveBassist(bass, g.bass) if g and g.bass else Bassist(bass)
        self._drummer = GrooveDrummer(drums, g.drums) if g and g.drums else Drummer(drums)
        self._parts = []
        self._bass = Musician("bass", self._bassist, "bass", rng=bass)
        self._drum = Musician("drums", self._drummer, "drums", rng=drums)
        self._part_musicians = []
        for p in g.parts if g else ():
            dice = self._dice(p.slot)
            player = player_for(p, dice)
            self._parts.append((p.slot, player))
            self._part_musicians.append(Musician(p.slot, player, "part", rng=dice))
        self.musicians = [self._bass, self._drum, *self._part_musicians]
        for m in self.musicians:                 # a new style, but the same people
            m.personality = self.personalities.get(m.slot, NEUTRAL)
            m.mood = moods.get(m.slot, 0.0)

    def set_personality(self, slot: str, who: Personality) -> None:
        """Swap one musician's character from the next bar written."""
        self.personalities[slot] = who
        for m in self.musicians:
            if m.slot == slot:
                m.personality = who

    def set_genre(self, genre: "Genre | None") -> None:
        """Change style from the next bar written, without losing the thread."""
        self.genre = genre
        self._hire()
        self._swing = None

    def set_chart(self, hints: Sequence[BarHint], chorus: int | None = None) -> None:
        self.hints, self.chorus = list(hints), chorus
        self._form = _lay_out(self.hints)

    # ----- taking a bar back -------------------------------------------------------

    # What writing a bar changes. What is changed by notes that really sounded
    # (the last kick, an answer under way) is not here: that cannot be taken back.
    _WRITTEN = ("_swing", "_last_bar", "_heat", "_busy", "_bass_feel", "_riding", "_driving", "_last_fill",
                "_quiet_bars", "_played", "_expected", "_intents", "_starts", "_lately", "_sheet")

    def save(self) -> Callable[[], None]:
        """Remember everything writing a bar changes, dice and memories included.
        Returns what puts it back."""
        band = {k: copy.copy(getattr(self, k)) for k in self._WRITTEN}
        dice, genre, answered = self._rng.getstate(), self.genre, self._last_answer
        motif_undo = self._motifs.save()         # so a taken-back bar leaves no false memory
        follower_undo = self._follower.save()
        people = []
        for m in self.musicians:
            mind = {k: copy.copy(getattr(m, k)) for k in ("memory", "mood", "now", "_heat", "_feel", "moved", "saying", "idea", "told", "turns", "held", "shape")}
            hands = {k: copy.copy(v) for k, v in vars(m.player).items() if k not in ("rng", "groove", "part")}
            people.append((m, mind, hands, m.rng.getstate(), m._dice.getstate()))

        def restore() -> None:
            motif_undo()
            follower_undo()
            drummer_spoke = self._last_answer != answered
            spoke_in = self._last_fill
            for k, v in band.items():
                if k != "_swing" or self.genre is genre:     # a new style brings its own swing
                    setattr(self, k, v)
            if drummer_spoke:                        # he answered since, and everybody heard it
                self._last_fill = max(self._last_fill, min(spoke_in, self._last_bar))
            self._rng.setstate(dice)
            here = {m.slot: m for m in self.musicians}
            for m, mind, hands, rng, own in people:
                now = here.get(m.slot)
                if now is not m:                     # a new style: new player, same person
                    if now is not None:
                        now.mood = mind["mood"]
                    continue
                vars(m).update(mind)
                vars(m.player).update(hands)
                m.rng.setstate(rng)
                m._dice.setstate(own)
        return restore

    # ----- a bar ahead ----------------------------------------------------------

    def bar_events(self, ctx: BarContext) -> list[StyleEvent]:
        now = ctx.start_beat - self.lookahead_beats
        if ctx.bar_idx <= self._last_bar:            # jumped back: forget what lies "ahead"
            self._last_fill = min(self._last_fill, ctx.bar_idx - 4)
            self._bassist._last_push = min(self._bassist._last_push, ctx.bar_idx - 4)
            for d in (self._expected, self._intents, self._starts, self._sheet):
                d.clear()
            self._lately = {}
            self._follower.forget()
            for m in self.musicians:                 # and what each musician lately played
                m.forget()
        self._last_bar = ctx.bar_idx
        heard = ""
        if self.tweaks.follow_chords:                # Jam Mode: play the chord he is playing now
            chord, then, h = self._follower.next_free(self._time_of(now)) if self.tweaks.free else self._follower.next_bar(ctx.chords, self._time_of(now))
            heard = h.symbol
            if chord is not None:                    # he is somewhere else than the chart
                ctx = replace(ctx, chords=[chord], splits=[ctx.beats_per_bar], next_chord=then, ahead=())
        feel = self.player.read(now, ctx.beats_per_bar)
        it = self._decide(ctx, feel, now)
        if heard:
            it = replace(it, heard=heard)
        if self.tweaks.motifs:                       # bring back an idea he keeps returning to
            onsets, pitches = self._his_figure(ctx)
            self._motifs.observe(ctx.bar_idx, onsets, pitches)
            m = self._motifs.recall(ctx.bar_idx)
            if m is not None and not it.fill and not it.ending and not it.solo:
                it = replace(it, hits=tuple(sorted(set(it.hits) | set(m.onsets))), motif=m.onsets)
        idea = None if it.ending or it.solo or not self.tweaks.idea else ideas.current(self.tweaks.idea, ctx.bar_idx, ctx.beats_per_bar)
        if idea:
            it = ideas.bend(it, idea, ctx.beats_per_bar)
        self._remember(ctx, it, now)
        q = ms_per_beat(ctx.bpm)
        n = len(self._form)
        home = self._form[ctx.bar_idx % n].hint.home
        if it.ending and home is not None:
            ctx = replace(ctx, chords=[home], splits=[ctx.beats_per_bar])
        if self.tweaks.follow_chords:
            starts = [sum(ctx.splits[:i]) for i in range(len(ctx.chords))]
            self._sheet[ctx.bar_idx] = list(zip(starts, ctx.chords))
        # The bandstand everyone reads this bar. Bass settles first, then drums, then the rest.
        here = self._form[ctx.bar_idx % n]
        stage = Stage(ctx, feel, it, here, self._form[(ctx.bar_idx + 1) % n], comp_density=self.tweaks.chords,
                      free_bass=self.tweaks.bass == "auto" and here.hint.bass == "auto"
                      and not (self.genre and (self.genre.bass or self.genre.bass_feel != "auto")),
                      absent=self._absent(), before=self._lately)
        if self.on_bar is not None or any(m.personality.sings or m.personality.echoes for m in self.musicians):
            self.said, self.rests = self._said(now, ctx.start_beat, ctx.beats_per_bar), self.player.silence(now)
            if any(m.personality.sings or m.personality.echoes for m in self.musicians) or it.solo and self.tweaks.interplay:
                stage.said, stage.rests = self.said, self.rests
        stage.idea = idea
        if self.tweaks.interplay:
            stage.interplay, stage.span = True, self._his_span(now)
            g = self.genre
            stage.roomy = g is None or g.family == "Jazz" and g.bass is None and g.drums is None and g.id != "gypsy"
            stage.before = {k: v for k, v in self._lately.items() if k not in stage.absent}
        if it.ending:
            strokes = self._drum.ending(stage)
            out = [self._event(self._drum, s.beat, 3.0, s.key, s.velocity, ctx, 0, 2, s.layer) for s in strokes]
            self._drum.remember(stage, strokes, "ending")
            if it.bass != "none":
                low = min(p for p in range(LOW, HIGH) if p % 12 == harmony_of(ctx.chords[0]).bass)
                out.append(self._event(self._bass, 0, ctx.beats_per_bar - 0.2, low, 68 + 26 * it.heat, ctx, 2, 2, "bass"))
            self._bass.now = it
            self._bass.remember(stage, [], "ending")
        else:
            turns = [self._bass_bar, self._drum_bar]
            if "drums" in self._bass.personality.listens_to and "bass" not in self._drum.personality.listens_to:
                turns.reverse()
            elif stage.interplay and interplay.leads(stage):
                turns.reverse()
            out = [e for turn in turns for e in turn(stage)]
        if not it.solo:
            voice = next((m for s in ("lead", "keys", "guitar") for m in self._part_musicians if m.slot == s and self.present(s)), None)
            for m in self._part_musicians:
                cues = (self._safely(m.ending, stage) if it.ending else self._safely(m.play, stage)) or []
                if idea and idea.bar >= 0 and idea.kind in ("riff", "vamp") and m.slot != "perc":      # one of them plays it too, the rest wait
                    cues = [Cue(q, n, p, 58 + 30 * it.heat + x, 0.0) for q, n, p, x in ideas.line(idea, ctx, 24)] if m is voice else []
                for c in cues:
                    a, z = self._pos(c.beat, it.swing), self._pos(c.beat + c.length, it.swing)
                    out.append(self._event(m, a, max(0.08, z - a), c.pitch, c.velocity, ctx, 1.0 + c.delay_ms, 3.0, "part"))
                m.remember(stage, cues)
        if idea:
            out = ideas.silence(idea, out, q, ctx.beats_per_bar)
        self._lately = stage.played
        if self.on_bar is not None:                  # what was really played, not only what was agreed
            b, d = self._bass.now or it, self._drum.now or it
            self._safely(self.on_bar, replace(it, bass=b.bass, fill=d.fill, fill_length=d.fill_length))
        return sorted(out, key=lambda e: e.t_offset_ms)

    def _bass_bar(self, stage: Stage) -> list[StyleEvent]:
        ctx, it, m, out = stage.ctx, stage.plan, self._bass, []
        line = self._safely(m.play, stage)
        if stage.idea and line:
            line = self._safely(self._bass_idea, stage, line) or line
        level = 50 + 44 * m.now.heat
        for beat, length, pitch, extra in self._plain_bass(ctx, it) if line is None else line:
            a, z = self._pos(beat, it.swing), self._pos(beat + length, it.swing)
            out.append(self._event(m, a, max(0.12, z - a - 0.02), pitch, level + extra, ctx, 2.0, 3.0,
                                   "ghost" if extra <= -10 else "sing" if m.saying == "sing" and beat >= 0.9 else "bass"))
        m.remember(stage, line or [])
        return out

    def _bass_idea(self, stage: Stage, line: list) -> list:
        now, bass = stage.idea, self._bass
        if now.kind == "bass_solo":
            bass.saying = "sing"
            base = 60                            # any octave: only the shape of it counts
            told = tuple((q, base + p) for q, p in now.figure)
            return conversation.sing(bass.player, stage.ctx, line, told, bass._dice, now.at)
        figure = ideas.line(now, stage.ctx)
        if not figure:
            return line
        bass.saying, bass.player._last = "sing", figure[-1][2]
        return figure

    def _drum_bar(self, stage: Stage) -> list[StyleEvent]:
        it, m = stage.plan, self._drum
        strokes = self._safely(m.play, stage) or []
        m.remember(stage, strokes, "solo" if it.solo else m.now.fill)
        return self._strokes(strokes, stage.ctx, it)

    def _his_figure(self, ctx: BarContext) -> tuple[tuple[float, ...], tuple[int, ...]]:
        """Where he struck in the last bar that is over (in eighths), and its line. The bar
        before the one to be written is still being played: the end of it is not known yet."""
        bpb = ctx.beats_per_bar
        a0 = ctx.start_beat - 2 * bpb
        attacks = self.player.attacks_between(a0, a0 + bpb)
        onsets = tuple(round((a.beat - a0) * 2) / 2 for a in attacks if 0 <= a.beat - a0 < bpb)
        pitches = tuple(p for a in attacks if (p := (a.high if a.high is not None else a.low)) is not None)
        return onsets, pitches

    def _said(self, now: float, start: float, bpb: int) -> tuple[tuple[float, int], ...]:
        """His last phrase as (beat, key), counted from a barline, in eighths."""
        got = self._his_phrase(now)
        if not got:
            return ()
        bar = start + math.floor((got[0].beat + 0.1 - start) / bpb) * bpb
        out: dict[float, int] = {}
        for a in got:
            key = a.high if a.high is not None else a.low
            if key is not None:
                out[round((a.beat - bar) * 2) / 2] = key
        return tuple(out.items())

    def _his_span(self, now: float) -> tuple[int, int] | None:
        """Where his hands have been these two bars, without the odd note far out."""
        keys = sorted(k for a in self.player.attacks_between(now - 8, now) for k in {a.low, a.high} if k is not None)
        return (keys[len(keys) // 8], keys[-1 - len(keys) // 8]) if keys else None

    def _absent(self) -> frozenset[str]:
        return frozenset(m.slot for m in self.musicians if not self.present(m.slot))

    def _decide(self, ctx: BarContext, feel: Feel, now: float) -> Intent:
        n, tw, g = len(self._form), self.tweaks, self.genre
        at = ctx.bar_idx % n
        here, after = self._form[at], self._form[(at + 1) % n]
        hint, chorus = here.hint, ctx.bar_idx // (self.chorus or n)
        silent = feel.loudness is None
        self._played |= not silent or tw.drive
        self._quiet_bars = self._quiet_bars + 1 if silent else 0

        # --- how hard: the player's touch now, against the usual one, plus the shape of the tune
        lately = self.player.loudness_now(now, tau=3.0)
        if silent:
            want, busy = 0.5 - 0.06 * min(3, self._quiet_bars) * tw.follow, 0.25
            if tw.drive:                             # nobody to follow: tell a story of their own
                want = 0.48 + 0.05 * min(4, chorus) + 0.07 * math.sin(2 * math.pi * here.since / 16)
                busy = 0.4 + 0.07 * min(4, chorus)
        else:
            z = self.player.energy_of(lately if lately is not None else feel.loudness)
            want, busy = 0.55 + 0.2 * z * tw.follow, 0.5 + ((feel.density - 3) / 8 - 0.5) * tw.follow   # his usual 7 attacks a bar = 0.5
        self._heat += (0.85 if want > self._heat else 0.75) * (_clip(want, 0.15, 0.95) - self._heat)
        self._busy += 0.75 * (_clip(busy, 0, 1) - self._busy)
        arc = 0.03 * min(3, chorus) if self._played else 0.0
        building = here.left <= 2 and n > 8 and after.hint.drums != "none" and not silent
        heat = _clip(self._heat + hint.lift + arc + (0.04 if building else 0.0), g.floor if g else 0.2, 0.95)
        heat = _clip(heat + tw.energy, 0.12, 1.0)
        busy = _clip(self._busy + tw.busy, 0, 1)

        # --- the feel of the time
        if self._swing is None:                      # faster tunes are played straighter
            self._swing = _clip(0.67 - 0.0007 * max(0.0, ctx.bpm - 80), 0.53, 0.67)
            if g and g.swing is not None:
                self._swing = g.swing
        if feel.swing is not None and not (g and g.straight):    # more off-beats, more trust
            self._swing += min(0.8, 0.12 * feel.swing_n) * (feel.swing - self._swing)
        if self.tweaks.swing is not None:
            self._swing = self.tweaks.swing

        section_start = here.since == 0 and (ctx.bar_idx == 0 or n >= 8)
        mark4 = here.since % 4 == 0
        mark8 = here.since % 8 == 0
        # Feels hold for a phrase; only a big change breaks in earlier.
        if mark4 or not 0.1 <= busy <= 0.85:
            self._bass_feel = "walk" if busy > 0.55 else "broken" if busy > 0.28 else "two"
        score = heat + 0.3 * busy
        if mark8 or score > 1.02 or score < 0.5:
            self._riding = score > (0.7 if self._riding else 0.82)
        if mark8:
            self._driving = busy > 0.5 or self._swing < 0.56
        bass = hint.bass if hint.bass != "auto" else self._bass_feel
        drums = hint.drums if hint.drums != "auto" else ("ride" if self._riding else "brushes")
        if g:                                        # the style decides, unless the chart wants silence
            if hint.bass != "none" and (g.bass or hint.bass == "auto"):
                bass = "groove" if g.bass else self._bass_feel if g.bass_feel == "auto" else g.bass_feel
            if hint.drums not in ("none", "hats") and (g.drums or hint.drums == "auto"):
                drums = "groove" if g.drums else drums if g.drum_feel == "auto" else g.drum_feel
        # A chart that says "two" or "walk" is a starting point, not a cage.
        if bass == "two" and busy > 0.8:
            bass = "walk"
        elif bass == "walk" and busy < 0.15 and not silent:
            bass = "broken"
        if tw.bass != "auto" and bass != "none":     # the player's own choice settles it
            bass = tw.bass
        if tw.drums != "auto" and drums != "none":
            drums = tw.drums

        solo = None
        if tw.trade and not ctx.last and drums != "none" and self.present("drums"):
            in_chorus = at % (self.chorus or n)
            if in_chorus // tw.trade % 2 == 1:
                solo, bass = (in_chorus % tw.trade, tw.trade), "none"

        # --- fills mark the form
        fill, length = "", 0.0
        since_fill = ctx.bar_idx - self._last_fill
        ends8, ends4 = here.since % 8 == 7, here.since % 4 == 3
        if self._played and drums != "none" and not ctx.last and after.hint.drums != "none":
            chance = 0.0
            if here.left == 1:
                fill, length, chance = "section", 2.5, 0.92
            elif drums != "hats" and since_fill >= 4 and here.left > 2:
                if ends8:
                    fill, length, chance = "phrase", 1.5, 0.65
                elif ends4:
                    fill, length, chance = "phrase", 1.0, 0.25
            if silent and self._quiet_bars > 3:
                chance *= 0.5                        # nobody to set up: just keep time
            if feel.density > 7:                     # he is talking: keep it short
                length = min(length, 1.5 if fill == "section" else 1.0)
            if since_fill < 2 or self._rng.random() >= chance * tw.fills or solo:
                fill, length = "", 0.0
        if fill:
            self._last_fill = ctx.bar_idx

        bpb = ctx.beats_per_bar
        spots = {round((a.beat - (ctx.start_beat - 2 * bpb)) * 2) / 2 for a in self.player.attacks_between(now - 2 * bpb, now)}
        return Intent(
            bar_idx=ctx.bar_idx, feel=feel, heat=heat, busy=busy, swing=self._swing, bass=bass, drums=drums,
            fill=fill, fill_length=length, hits=feel.hits if tw.accents else (), driving=self._driving, solo=solo,
            section_start=section_start, chorus_start=at == 0,
            phrase_end=ends8 or here.left == 1, since_start=here.since, low_hand=feel.low_hand,
            his_spots=frozenset(spots), next_plays_bass=not ctx.last and after.hint.bass not in ("none", "pedal"),
            ending=ctx.last and self._played and (bass != "none" or drums != "none"),
        )

    def _remember(self, ctx: BarContext, it: Intent, now: float) -> None:
        """Keep what the faster reactions need about this bar and the one playing."""
        for d in (self._expected, self._intents, self._starts, self._sheet):
            for old in [k for k in d if k < ctx.bar_idx - 1]:
                del d[old]
        self._expected[ctx.bar_idx] = self.player.loudness_now(now, tau=3.0)
        self._intents[ctx.bar_idx] = it
        self._starts[ctx.bar_idx] = (ctx.start_beat, ctx.beats_per_bar, ctx.bpm)
        if it.fill:
            self._answering = None

    # ----- inside the bar ---------------------------------------------------------

    def _bar_at(self, beat: float) -> int | None:
        for i, (start, bpb, _) in self._starts.items():
            if start - 0.2 <= beat < start + bpb - 0.2:
                return i
        return None

    def shape(self, ev: StyleEvent, beat: float) -> StyleEvent | None:
        """Last look at a note as it is about to sound: the same note at the right
        loudness, or None to leave it out."""
        layer = getattr(ev, "layer", "")
        if self._answering and self.player.attacks_between(self._answering[0], beat - 0.02):
            if beat < self._answering[1] + 0.7:      # hardly a word was said: it does not count
                self._last_answer = -99.0
            self._answering, self._answer_id = None, self._answer_id + 1       # he is back
        if self._answering and self._answering[1] - 0.1 <= beat < self._answering[2] - 0.1 and layer in ("time", "comp", "swirl", "kick") \
                and ev.channel_kind == "drums" and ev.pitch not in HATS:
            return None                              # the drummer's hands are busy answering
        if layer.startswith("answer") and layer != f"answer{self._answer_id}":
            return None                              # he came back in: stop talking
        if ev.pitch == KICK and ev.channel_kind == "drums" and 0 <= beat - self._last_react < 0.4:
            return None                              # already kicked, with his accent
        if ev.pitch == KICK and ev.velocity > 35:
            self._last_kick = beat
        bar = self._bar_at(beat)
        if self.tweaks.follow_chords and bar in self._sheet and ev.channel_kind not in ("drums", "perc"):
            ev = self._with_him(ev, beat, bar)
        if self.tweaks.interplay and layer == "part" and ev.channel_kind != "perc" and interplay.rubs(ev.pitch, self.player.keys_held):
            return None                              # it would grind against a key he is holding
        if layer == "sing" and bar is not None and len(self.player.attacks_between(self._starts[bar][0] - 0.8, beat - 0.02)) >= 2:
            ev = replace(ev, velocity=max(8, round(0.72 * ev.velocity)))     # he is back: finish the thought under him
        was = self._expected.get(bar) if bar is not None else None
        is_now = self.player.loudness_now(beat)
        if was is None or is_now is None:
            return ev
        gain = _clip(self.tweaks.follow * (CLOSER if self.tweaks.interplay else FOLLOW) * LAYER_FOLLOW.get(layer, 1.0) * (is_now - was), -20 if self.tweaks.interplay else -14, 20 if self.tweaks.interplay else 14)
        return replace(ev, velocity=int(_clip(round(ev.velocity + gain), 8, 116)))

    def chords_of(self, bar: int) -> list[str]:
        """Jam Mode: the chords a bar was written on. Empty when the band just reads the chart."""
        return [c.raw for _, c in self._sheet.get(bar, [])]

    def _time_of(self, beat: float) -> float | None:
        """A beat as the piano's notes are stamped; None before the clock runs."""
        if self.player.grid is None:
            return None
        t0, beat0, spb = self.player.grid
        return t0 + (beat - beat0) * spb

    def _with_him(self, ev: StyleEvent, beat: float, bar: int) -> StyleEvent:
        """Jam Mode: he has changed chord since this bar was written, so change with him."""
        start, _, bpm = self._starts[bar]
        t, began, spb = self._time_of(beat), self._time_of(start), 60.0 / bpm
        if t is None or began is None:
            return ev
        chord = [c for at, c in self._sheet[bar] if at <= max(0.0, beat - start) + 0.05][-1]
        before = self._sheet[bar - 1][-1][1] if bar - 1 in self._sheet else None
        heard = self._follower.now(chord, before, t, began, spb, self.tweaks.free)
        return ev if heard is None else replace(ev, pitch=retuned(ev.pitch, harmony_of(chord), heard, ev.channel_kind == "bass"))

    def checkpoint(self, beat: float) -> list[StyleEvent]:
        """Called twice a beat. Returns notes to add, timed from ``beat``."""
        bar = self._bar_at(beat)
        if bar is None or bar not in self._intents:
            return []
        it, (start, bpb, bpm) = self._intents[bar], self._starts[bar]
        if self._answering:
            if beat >= self._answering[2]:
                self._answering = None
            return []
        keen = self.tweaks.answers
        if it.drums == "none" or it.fill or it.ending or it.solo or bpb != 4 or not keen or beat - self._last_answer < 8 / keen:
            return []
        phrase = self._his_phrase(beat)
        if len(phrase) < 3:
            return []
        # Has he finished? Quiet, and for clearly longer than between his notes.
        pace = median(b.beat - a.beat for a, b in zip(phrase, phrase[1:]))
        gap = beat - phrase[-1].beat
        if not (0.6 <= self.player.silence(beat) < 6 and gap >= max(1.2, 1.7 * pace)):
            return []
        # Say it back at the same place in the beat, over the barline if need be,
        # from whichever of his notes lets the answer start soonest.
        soonest = math.floor(beat * 2 + 1.1) / 2
        k = min(range(len(phrase) - 2),
                key=lambda k: math.ceil(soonest - phrase[k].beat - 0.2) + phrase[k].beat - 0.1 * min(5, len(phrase) - k))
        phrase = phrase[k:]
        shift = math.ceil(soonest - phrase[0].beat - 0.2)
        top, low = max(a.velocity for a in phrase), min(a.velocity for a in phrase)
        spots: list[tuple[float, float]] = []
        for a in phrase:
            q = round((a.beat + shift) * 2) / 2 - start
            if q >= soonest - start and (not spots or q > spots[-1][0]):
                spots.append((q, (a.velocity - low) / max(1, top - low)))
        if len(spots) < 2:
            return []
        first = spots[0][0] + start
        self._last_answer = beat
        self._last_fill = bar
        self._answer_id += 1
        self._answering = (beat, first, spots[-1][0] + start + 0.6)
        ctx = BarContext(bar, (), (), None, bpb, bpm, 0, start)
        tag = f"answer{self._answer_id}"
        strokes = [s._replace(layer=tag) for s in self._drummer.answer(spots, it.heat)]
        q_ms = ms_per_beat(bpm)
        return [replace(e, t_offset_ms=int(e.t_offset_ms - (beat - start) * q_ms)) for e in self._strokes(strokes, ctx, it)]

    def _his_phrase(self, beat: float) -> list[Attack]:
        """The last thing he played, up to a bar of it, back to the previous breath."""
        got: list[Attack] = []
        for a in reversed(self.player.attacks_between(beat - 9, beat)):
            if got and (got[-1].beat - a.beat > 1.3 or got[0].beat - a.beat > 3.6):
                break
            got.append(a)
        return got[::-1]

    # ----- at once -------------------------------------------------------------------

    def react(self, attack: Attack, beat: float) -> list[StyleEvent]:
        """He has just struck ``attack``. Returns notes to play this instant."""
        bar = self._bar_at(beat)
        it = self._intents.get(bar) if bar is not None else None
        keen = self.tweaks.accents
        if it is None or it.drums == "none" or it.solo or not keen or beat - self._last_react < REACT_EVERY or beat - self._last_kick < 0.2 or self.player.heard < 12:
            return []
        if not self.player.is_accent(attack, ACCENT / keen):
            return []
        self._last_react = beat
        out: list[StyleEvent] = [BandEvent(0, "drums", KICK, int(_clip(48 + 34 * it.heat, 8, 104)), 120, "react")]
        if self.player.is_accent(attack, BIG_ACCENT / keen) and it.drums != "hats" and beat - self._last_crash >= 8:
            self._last_crash = beat
            out.append(BandEvent(0, "drums", CRASH, int(38 + 30 * it.heat), 200, "react"))
        return out

    # ----- helpers --------------------------------------------------------------------

    @staticmethod
    def _safely(play: Callable, *args):
        """One musician's mistake must not silence the other."""
        try:
            return play(*args)
        except Exception:  # noqa: BLE001
            log.exception("bar %s", args[0] if args else "")
            return None

    @staticmethod
    def _plain_bass(ctx: BarContext, it: Intent) -> list[tuple[float, float, int, float]]:
        if it.bass == "none" or not ctx.chords:
            return []
        out, at = [], 0
        for c, n in zip(ctx.chords, ctx.splits):
            out.append((float(at), n - 0.2, LOW + (harmony_of(c).bass - LOW) % 12, 2.0))
            at += n
        return out

    def _pos(self, beat: float, swing: float) -> float:
        """Where a written beat falls once swung: off-beat eighths, or in styles
        that swing their sixteenths, every second sixteenth."""
        whole = int(beat)
        part = beat - whole
        if self.genre and self.genre.swing_sixteenths:
            for off, half in ((0.25, 0.0), (0.75, 0.5)):
                if abs(part - off) < 0.01:
                    return whole + half + swing / 2
            return beat
        return whole + swing if abs(part - 0.5) < 0.01 else beat

    def _strokes(self, strokes: Sequence[Stroke], ctx: BarContext, it: Intent) -> list[StyleEvent]:
        fill_from = min((s.beat for s in strokes if s.layer == "fill"), default=99.0)
        out = []
        for s in strokes:
            if s.layer in ("time", "comp", "swirl", "kick") and s.beat >= fill_from - 0.01 and s.key not in HATS:
                continue                             # two hands: the fill takes over from the time
            if s.layer == "swirl":                   # starts early: a brush takes time to speak
                out.append(self._event(self._drum, s.beat, 1.05, s.key, s.velocity, ctx, -22.0, 5.0, s.layer))
            else:
                late = {"comp": 4.0, "kick": 1.0}.get(s.layer, -2.0 if s.key == KIT["ride"] else 0.0)
                out.append(self._event(self._drum, self._pos(s.beat, it.swing), 0.29, s.key, s.velocity, ctx, late, 3.0, s.layer))
        return out

    def _event(self, who: Musician, beat: float, length: float, pitch: int, vel: float,
               ctx: BarContext, late: float, loose: float, layer: str) -> StyleEvent:
        q = ms_per_beat(ctx.bpm)
        g = who.rng.gauss
        loose *= self.tweaks.loose
        late += self.tweaks.lay_back + who.personality.time_feel
        return BandEvent(
            t_offset_ms=int(round(beat * q + _clip(g(late, loose), late - 2.5 * loose, late + 2.5 * loose))),
            channel_kind=who.slot,  # type: ignore[arg-type]
            pitch=pitch,
            velocity=int(_clip(round(vel + g(0, 2.5)), 8, 116)),
            duration_ms=max(30, int(round(length * q))),
            layer=layer,
        )
