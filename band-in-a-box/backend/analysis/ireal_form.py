"""Read an iReal chart the way a band does: repeats, endings, D.S., coda and all.

``pyRealParser`` writes simple repeats out by itself, so its bars cannot be put
together again with the marks in the original text. This reads the original text
once, keeps every mark on its own bar, and walks the form.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .ireal import _normalize_chord

_CHORD = re.compile(r"[A-GW][b#]?(?:sus|alt|add|[-+^hob#\d])*(?:\*[^*]*\*)?(?:sus|alt|add|[-+^hob#\d])*(?:/[A-G][b#]?)?")
_TOKEN = re.compile(r"<(?P<text>[^>]*)>|\*(?P<label>[A-Za-z])|(?P<bar>[|\[\]{}Z])|N(?P<ending>\d)|T(?P<time>\d\d)|(?P<alt>\([^)]*\))"
                    r"|(?P<chord>" + _CHORD.pattern + r")|(?P<sign>[xrnpSQUf])|(?P<skip>.)", re.S)
MAX_BARS = 600
MAX_TIMES = 4                    # an open vamp marked 8x is plenty at four


@dataclass
class Bar:
    chords: list[str] = field(default_factory=list)
    label: str = ""
    opens: bool = False          # {
    closes: int = 0              # } and how many times in all
    ending: int = 0              # N1, N2 ...
    segno: bool = False
    coda_before: bool = False    # the sign stands before the bar's chords
    coda_after: bool = False
    fine: bool = False
    jump: str = ""               # the words of a D.C. or D.S.
    end: bool = False            # a double bar closes here


def main_time(text: str) -> tuple[int, int] | None:
    """The time signature most of the chart is in. The band keeps one meter for a whole tune,
    so for a chart that changes, the first one written can be the wrong one. None if none is written."""
    marks = list(re.finditer(r"T(\d\d)", text))
    count: dict[str, float] = {}
    for m, after in zip(marks, [*marks[1:], None]):
        part = text[m.end():after.start() if after else len(text)]
        quarters = 4.0 if m[1] == "12" else 4 * int(m[1][0]) / int(m[1][1])      # by time, not by bars: a 2/4 bar is a short one
        count[m[1]] = count.get(m[1], 0) + quarters * max(1, len(read_bars(part)))
    if not count:
        return None
    best = max(count, key=lambda k: count[k])        # the first written wins a tie
    return (12, 8) if best == "12" else (int(best[0]), int(best[1]))


def read_bars(text: str) -> list[Bar]:
    bars: list[Bar] = []
    now, content, copies = Bar(), False, 0
    last_chords: list[str] = []
    times, sign_next = 0, False

    def close() -> None:
        nonlocal now, content, copies, last_chords, sign_next
        if content:
            if copies == 1:
                now.chords = list(bars[-1].chords) if bars else []
            elif copies == 2:                        # one sign for the last two bars
                first, second = (bars[-2], bars[-1]) if len(bars) > 1 else (now, now)
                bars.append(Bar(list(first.chords), now.label, now.opens, 0, now.ending, now.segno, now.coda_before))
                now = Bar(list(second.chords), coda_after=now.coda_after, fine=now.fine, jump=now.jump)
            elif not now.chords:
                now.chords = last_chords[-1:]
            bars.append(now)
            last_chords = now.chords or last_chords
            now, content, copies = Bar(coda_before=sign_next), False, 0
            sign_next = False

    for m in _TOKEN.finditer(text):
        kind, value = m.lastgroup, m.group(m.lastgroup)
        if kind == "bar":
            had = content
            close()
            if value == "{":
                now.opens = True
            elif value == "}" and bars:
                bars[-1].closes = max(2, times)
                times = 0
            if value in "]Z}" and bars and (had or value != "}"):
                bars[-1].end = True
        elif kind == "label":
            now.label = {"i": "Intro", "v": "Verse", "V": "Verse"}.get(value, value)
        elif kind == "ending":
            now.ending = int(value)
        elif kind == "text":
            words = value.lower().strip()
            count = re.search(r"(?:^|\s|\*\d\d)(\d+)x", words)
            if count:
                times = min(MAX_TIMES, int(count.group(1)))
            if re.fullmatch(r"[\W\d]*fine\W*", words):
                now.fine = True
            elif re.search(r"d\. ?[cs]\.", words):
                now.jump = words
        elif kind == "chord":
            if value[0] == "W":                      # same chord over a new bass note
                root = (now.chords or last_chords or [""])[-1].split("/")[0]
                name = root + (value[value.index("/"):] if "/" in value else "") if root else ""
            else:
                name = _normalize_chord(value)
            if name:
                now.chords.append(name)
                content = True
        elif kind == "sign":
            if value == "x":
                copies, content = 1, True
            elif value == "r":
                copies, content = 2, True
            elif value in "np":
                content = True
                if value == "p" and now.chords:      # a slash: the chord lasts another beat
                    now.chords.append(now.chords[-1])
            elif value == "S":
                now.segno = True
            elif value == "Q":
                if content and now.coda_after:       # the second of a pair opens the coda itself
                    sign_next = True
                elif content:
                    now.coda_after = True
                else:
                    now.coda_before = True
    if not content and bars:                         # signs after the last bar belong to it
        bars[-1].coda_after |= now.coda_before
        bars[-1].fine |= now.fine
        bars[-1].jump = bars[-1].jump or now.jump
    close()
    for b in bars:                                   # slashes only matter when they change the split
        if len(set(b.chords)) == 1:
            b.chords = b.chords[:1]
    return bars


def unroll(bars: list[Bar]) -> list[tuple[int, Bar]]:
    """The bars in the order they are played, once through."""
    n = len(bars)
    jump_at = {}
    for i, b in enumerate(bars):
        if b.jump:                                   # it happens at the end of its section
            jump_at[next((k for k in range(i, n) if bars[k].end), n - 1)] = b.jump
    to_coda = any("coda" in j for j in jump_at.values())
    codas = [i for i, b in enumerate(bars) if b.coda_before]
    stop = n
    if not to_coda and codas and codas[-1] > n // 2 and codas[-1] >= max(jump_at, default=0):
        stop = codas[-1]                             # a coda nobody is sent to is for the last time only

    out: list[tuple[int, Bar]] = []
    i, turn, back = 0, 1, 0                          # bar, which time through, where the repeat starts
    repeating = True
    jumped, towards = False, ""
    in_last_ending = False
    while i < stop and len(out) < MAX_BARS:
        b = bars[i]
        if b.opens and not jumped and i != back:
            back, turn, repeating = i, 1, True
        elif b.opens and not repeating and not jumped:
            back, turn, repeating = i, 1, True
        if b.ending and b.ending != turn:
            there = next((k for k in range(i + 1, stop) if bars[k].ending == turn), None)
            if there is not None and not (b.ending > turn):
                i = there
                b = bars[i]
            elif there is None and b.ending < turn:  # no such ending: carry on after this one
                after = next((k + 1 for k in range(i, stop) if bars[k].closes or bars[k].end), stop)
                i, repeating = after, False
                continue
        if b.ending and b.ending == turn:
            more = next((k for k in range(i + 1, stop) if bars[k].ending == turn + 1 or bars[k].opens), None)
            if more is None or bars[more].ending != turn + 1:
                repeating, in_last_ending = False, True
        if jumped and "coda" in towards and b.coda_before and codas and i != codas[-1]:
            i, towards = codas[-1], ""
            continue
        out.append((i, b))
        if jumped:
            if "coda" in towards and b.coda_after:
                after = [k for k in codas if k > i] or [k for k, x in enumerate(bars) if x.coda_after and k > i]
                if after:
                    i, towards = after[-1], ""
                    continue
            if b.fine or (re.search(r"end", towards) and in_last_ending and b.end):
                break
        if b.closes and repeating and not jumped:
            if turn < b.closes or _ending_follows(bars, back, i):
                turn += 1
                i = back
                continue
            repeating, turn = False, 1
        if i in jump_at and not jumped:
            towards, jumped, repeating, in_last_ending = jump_at[i], True, False, False
            i = next((k for k, x in enumerate(bars) if x.segno), 0) if ".s" in towards else 0
            ordinal = re.search(r"(\d)\s*(?:st|nd|rd|th)", towards)
            turn = int(ordinal.group(1)) if ordinal else max([x.ending for x in bars] + [1])
            continue
        if not repeating and not jumped:
            turn = 1
        i += 1
    return out


def _ending_follows(bars: list[Bar], back: int, i: int) -> bool:
    """Does another ending of this same repeat follow bar ``i``?"""
    turn = max((x.ending for x in bars[back:i + 1]), default=0)
    if not turn:
        return False
    for x in bars[i + 1:]:
        if x.opens:
            return False
        if x.ending == turn + 1:
            return True
    return False


def play_order(text: str) -> tuple[list[list[str]], dict[int, str], int]:
    """(bars, {bar: section name}, bars of introduction) once through the tune."""
    order = [(i, b) for i, b in unroll(read_bars(text)) if b.chords]
    marks = {k: b.label for k, (_, b) in enumerate(order) if b.label}
    intro = 0
    if marks.get(0) == "Intro":
        intro = min((k for k in marks if k), default=0)
    return [b.chords for _, b in order], marks, intro
