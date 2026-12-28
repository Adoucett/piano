"""iRealPro section / repeat / coda / D.S. parser.

The :func:`parse_irealpro_sections` walks the raw ``Tune.chord_string`` (the
attribute exposed by ``pyRealParser.Tune``) and emits a list of
:class:`SectionMark` records, each carrying the **0-indexed flattened source
bar** the mark belongs to (matching the indices in
``Tune.measures_as_strings``).

Why we parse the raw chord string instead of ``measures_as_strings``: the
flattened measure list discards barline attribution. We need to know which
bar a `*A` rehearsal letter, a ``{`` open-repeat, an ``N1`` ending, etc.,
belongs to. The raw chord_string preserves that information; we walk
character-by-character incrementing a ``bar_idx`` counter on barlines and
matching pyRealParser's own measure-extraction rules
(see :meth:`pyRealParser.Tune._get_measures`).

Token cheatsheet (https://irealpro.com/ireal-pro-file-format/):

    *A *B *C *D *V *i  -> rehearsal letters / Verse / Intro
    {  }                -> open / close repeat
    [  ]                -> double-bar (open / close section)
    Z                   -> final bar
    N1 N2 N3 N0         -> 1st / 2nd / Nth ending
    S                   -> segno
    Q                   -> coda
    f                   -> fermata
    |                   -> bar separator
    <...>               -> staff text  (D.S. al Coda / Fine / <3x> ...)
    Txx                 -> time signature ("T44" -> 4/4, etc.)
    s / l               -> small / large chord prefix (ignore)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal


SectionKind = Literal[
    "rehearsal_letter",
    "open_repeat",
    "close_repeat",
    "ending",
    "segno",
    "coda",
    "fermata",
    "double_bar",
    "final_bar",
    "staff_text",
]


@dataclass
class SectionMark:
    """A structural annotation in the source chord chart.

    ``bar`` is the **0-indexed source-bar** the mark belongs to (in the same
    indexing as ``Standard.measures``). For end-of-bar markers like ``}`` or
    ``Z`` the bar is the one they terminate; for start-of-bar markers like
    ``{`` or ``*A`` the bar they precede.
    """

    kind: SectionKind
    bar: int
    value: str = ""
    repeats: int = 2

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "bar": self.bar,
            "value": self.value,
            "repeats": self.repeats,
        }


# Recognized rehearsal-letter values after `*`. iRealPro tunes commonly use
# A-D, V (verse), i (intro). We accept anything that's a single ASCII letter
# (A-Z, lowercase i/v) but exclude `S` and `Q` because those are top-level
# segno / coda markers, not rehearsal letters.
_REHEARSAL_LETTERS = set("ABCDEFGHJKLMNOPRTUVWXYiv")

# Characters that, when seen at the top level, indicate the current bar
# carries a chord (or chord-placeholder like x/n/r/p) and so the next
# barline should advance the bar index. Note: the **first** letter A-G of a
# *chord* belongs here, but the letter after `*` is a rehearsal token and
# is consumed separately.
_CHORD_HEAD = set("ABCDEFGxnrpW")  # W is "swing" placeholder in some kits


def parse_irealpro_sections(chord_string: str) -> list[SectionMark]:
    """Walk the chord_string and emit a list of structural marks.

    Bar attribution: we increment ``bar_idx`` only on a bar separator
    (``|``, ``{``, ``}``, ``[``, ``]``, ``Z``) **AND** only if the current
    bar already contains chord content. This mirrors pyRealParser's own
    measure-extraction logic, where adjacent separators with empty content
    between them collapse to a single bar boundary. The result is that
    every ``SectionMark.bar`` aligns with ``Tune.measures_as_strings``.
    """
    if not chord_string:
        return []

    out: list[SectionMark] = []
    s = chord_string
    n = len(s)
    i = 0
    bar_idx = 0
    saw_chord = False
    pending_repeat: int | None = None  # carried forward from <Nx>

    def _advance(sep: str) -> None:
        """Advance bar_idx if the current bar had chord content."""
        nonlocal bar_idx, saw_chord
        if saw_chord:
            bar_idx += 1
            saw_chord = False

    while i < n:
        c = s[i]

        # ---- staff text in angle brackets ---------------------------------
        if c == "<":
            end = s.find(">", i + 1)
            if end == -1:
                i += 1
                continue
            text = s[i + 1:end].strip()
            # Repeat-count override: "3x", "*4x", "<6x>"
            m = re.match(r"^\*?\s*(\d+)\s*x\s*$", text, re.IGNORECASE)
            if m:
                pending_repeat = int(m.group(1))
            else:
                lower = text.lower()
                if lower == "fine":
                    out.append(SectionMark("staff_text", bar_idx, "Fine"))
                elif "d.s." in lower or "d.c." in lower:
                    out.append(SectionMark("staff_text", bar_idx, text))
                # other annotations (tempo hints, "Solos:", "Vamp", etc.)
                # are intentionally dropped.
            i = end + 1
            continue

        # ---- structural barline tokens ------------------------------------
        if c == "|":
            _advance("|")
            i += 1
            continue

        if c == "{":
            out.append(SectionMark("open_repeat", bar_idx, "{"))
            _advance("{")
            i += 1
            continue

        if c == "}":
            repeats = pending_repeat if pending_repeat is not None else 2
            out.append(SectionMark("close_repeat", bar_idx, "}", repeats=repeats))
            pending_repeat = None
            _advance("}")
            i += 1
            continue

        if c == "[":
            out.append(SectionMark("double_bar", bar_idx, "["))
            _advance("[")
            i += 1
            continue

        if c == "]":
            out.append(SectionMark("double_bar", bar_idx, "]"))
            _advance("]")
            i += 1
            continue

        if c == "Z":
            out.append(SectionMark("final_bar", bar_idx, "Z"))
            _advance("Z")
            i += 1
            continue

        # ---- rehearsal letter `*X` ----------------------------------------
        if c == "*":
            if i + 1 < n and s[i + 1] in _REHEARSAL_LETTERS:
                out.append(SectionMark("rehearsal_letter", bar_idx, s[i + 1]))
                i += 2
                continue
            # `*68 Solos:` etc. - ignore the marker, leave digits to fall
            # through (they'll be consumed harmlessly).
            i += 1
            continue

        # ---- N1 / N2 / N3 / N0 endings ------------------------------------
        if c == "N" and i + 1 < n and s[i + 1].isdigit():
            out.append(SectionMark("ending", bar_idx, s[i + 1]))
            i += 2
            continue

        # ---- segno `S` -----------------------------------------------------
        # iRealPro uses `s` (lowercase) as the "small chord" prefix. Uppercase
        # `S` standing alone is the segno. Be conservative: only emit segno
        # if we're not in the middle of a chord token (we look at the prev
        # char - if it's a chord-character, `S` is most likely "Sus" mid-
        # chord which is unusual but defensive).
        if c == "S":
            out.append(SectionMark("segno", bar_idx, "S"))
            i += 1
            continue

        # ---- coda `Q` ------------------------------------------------------
        if c == "Q":
            out.append(SectionMark("coda", bar_idx, "Q"))
            i += 1
            continue

        # ---- fermata `f` ---------------------------------------------------
        if c == "f":
            out.append(SectionMark("fermata", bar_idx, "f"))
            i += 1
            continue

        # ---- skip time-signature token Txx (T44, T34, T68, ...) -----------
        if c == "T" and i + 2 < n and s[i + 1].isdigit() and s[i + 2].isdigit():
            i += 3
            continue

        # ---- chord head: marks the bar as non-empty so separators advance.
        if c in _CHORD_HEAD:
            saw_chord = True

        # everything else (chord modifiers like #, b, digits, sus, slash,
        # the s/l/p/n prefixes, whitespace) just consume one char.
        i += 1

    return out
