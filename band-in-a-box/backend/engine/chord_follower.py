"""Jam Mode: which chord should the band play next, given the chart and what he plays?

The next bar is written almost a beat before it starts, so the chord he is playing
then is the one of the bar that is *ending*. Playing that would keep the band a bar
behind him. So:

- **As long as he is mostly on the chart, the chart is right**, its next chord included.
  One bar of something else is a substitution: :meth:`now` goes along with it inside
  that bar, note by note, and the next bar is the chart's again.
- **When he keeps going elsewhere** it is a jam. His own changes are remembered bar by
  bar, and once a sequence comes round again the band plays what followed it last time.
  Something new is held until he moves on.
- Two bars without a clear chord, or a few on the chart, and the band is back on it.

In a **free jam** there is no chart to be on: every bar is his. The next chord is what
followed last time; the first time round, a chord that has lasted as long as his chords
do is expected to move up a fourth, as they do in jazz more often than anything else.
While he rests or plays single notes his changes simply go round.

Nothing here is random and only his notes and the beat are used, so a replay follows alike.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence

from ..analysis.changes import ParsedChord, parse_chord_symbol
from .harmony import Harmony, harmony_of
from .harmony_ear import HarmonyEar, Heard

LONGEST = 8                      # bars of his changes compared when looking for where he is
SHORTEST = 2                     # ... and the least that counts as having been here before
NAMES = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
KEEP = 64                        # bars remembered
JAM = (2, 6)                     # this many bars off the chart in the last so many: he means it
ON_TIME = 0.12                   # beats: ahead of the barline by less than this is on it
SETTLE_S = 0.02                  # a chord half struck says something else
EARLY = 0.6                      # beats: a chord struck this long before the barline is the next bar's

__all__ = ["ChordFollower", "retuned"]


def _same(a: ParsedChord, b: ParsedChord) -> bool:
    x, y = harmony_of(a), harmony_of(b)
    return x.root == y.root and (x.third == 3) == (y.third == 3)


class ChordFollower:
    def __init__(self) -> None:
        self.ear = HarmonyEar()
        self.reset()

    def reset(self) -> None:
        self.ear.reset()
        self.forget()

    def forget(self) -> None:
        """The tune jumped: his place in his own changes is lost, the ear is not."""
        self._his: list[ParsedChord] = []        # one for every bar gone by
        self._chart: tuple[ParsedChord, ...] = ()    # what was written for the bar now playing
        self._out: tuple[bool, ...] = ()         # the last few bars: was he off the chart?
        self._unsure = 0
        self._played: ParsedChord | None = None  # free jam: what the band is on in the bar now ending

    def save(self) -> Callable[[], None]:
        """A bar taken back never happened."""
        was = (list(self._his), self._chart, self._out, self._unsure, self._played)

        def restore() -> None:
            self._his, self._chart, self._out, self._unsure, self._played = list(was[0]), *was[1:]
        return restore

    # ----- a bar ahead ----------------------------------------------------------------

    def next_bar(self, chart: Sequence[ParsedChord], t: float) -> tuple[ParsedChord | None, ParsedChord | None, Heard]:
        """Called once a bar. ``chart`` is written for the bar to come. Returns the chord to
        play instead, the one probably after it (None, None: play the chart), and what was heard."""
        h, before = self.ear.read(t), self._chart
        self._chart = tuple(chart)
        here = before[-1] if before else None    # the chord of the bar that is ending
        out = False
        if h.scores is not None and any(h.fits(c) for c in before):
            self._unsure = 0
        elif h.chord is not None:
            out, self._unsure, here = True, 0, h.chord
        else:
            self._unsure += 1
            if self._his and self._out and self._out[-1]:      # no news: still where he was
                out, here = True, self._his[-1]
        self._out = (*self._out, out)[-JAM[1]:]
        if here is not None:
            self._his = [*self._his, here][-KEEP:]
        if self._unsure >= 2:
            self._out = ()
        if before and sum(self._out) < JAM[0] or not self._his or not any(self._out):
            return None, None, h
        if not out:                              # on the chart for now: leave it only for what we know comes next
            after = self._after(self._his)
            return (None, None, h) if after is None else (after, self._after([*self._his, after]) or after, h)
        after = self._after(self._his) or here
        return after, self._after([*self._his, after]) or after, h

    def next_free(self, t: float | None) -> tuple[ParsedChord | None, ParsedChord | None, Heard]:
        """As :meth:`next_bar`, with no chart to go by. None until he has played a chord."""
        h, was = self.ear.read(t), self._played
        here = h.chord
        if here is None:                         # resting, a line, or not clear: he is where the band is
            here = was or (self._his[-1] if self._his else None)
        elif was is not None and _same(here, was) and any(c is was for c in self._his):
            here = was                           # one name for what he played before; our own guess gives way to him
        if here is None:
            return None, None, h
        self._his = [*self._his, here][-KEEP:]
        after = self._after(self._his) or self._guess(self._his)
        self._played = after
        return after, self._after([*self._his, after]) or after, h

    @staticmethod
    def _guess(his: list[ParsedChord]) -> ParsedChord:
        """The first time round: does his chord stay, or is it due to move, and where to?"""
        runs: list[list] = []
        for c in his:
            if runs and _same(runs[-1][0], c):
                runs[-1][1] += 1
            else:
                runs.append([c, 1])
        now, lasted = runs[-1]
        usual = sorted(n for _, n in runs[-4:-1])
        h = harmony_of(now)
        if not usual or lasted < usual[len(usual) // 2] or h.third != 3 and not h.dominant:
            return now
        up = parse_chord_symbol(NAMES[(h.root + 5) % 12] + ("7" if h.third == 3 else "7sus"))
        return up or now

    @staticmethod
    def _after(his: list[ParsedChord]) -> ParsedChord | None:
        """What followed the last time his changes went like this; the longest memory wins."""
        best, found = SHORTEST - 1, None
        for j in range(len(his) - 2, -1, -1):    # newest first
            k = 0
            while k < LONGEST and j - k >= 0 and _same(his[j - k], his[-1 - k]):
                k += 1
            if k > best:
                best, found = k, his[j + 1]
        return found

    # ----- inside the bar -------------------------------------------------------------

    def now(self, chord: ParsedChord, before: ParsedChord | None, t: float, bar_began: float, spb: float,
            free: bool = False) -> Harmony | None:
        """He has struck another chord in this bar than the one written: which? None if not.
        ``before`` is what the bar before was written on."""
        if not bar_began - EARLY * spb <= self.ear.struck <= t - SETTLE_S:
            return None                          # nothing new from him in this bar, or his chord is still landing
        h = self.ear.read(t)
        if h.chord is None or (_same(h.chord, chord) if free else h.fits(chord)):
            return None
        if self.ear.struck < bar_began - ON_TIME * spb and before is not None and (_same(h.chord, before) if free else h.fits(before)):
            return None                          # not the next chord early, but the last one once more
        return harmony_of(h.chord)


def retuned(pitch: int, written: Harmony, heard: Harmony, bass: bool) -> int:
    """The nearest note that says ``heard`` where ``pitch`` said ``written``."""
    pc = pitch % 12
    if bass and pc == written.bass:
        wanted = {heard.bass}
    elif pc in heard.scale:
        return pitch
    else:
        wanted = heard.tones
    return min((p for p in range(pitch - 6, pitch + 7) if p % 12 in wanted), key=lambda p: (abs(p - pitch), p))
