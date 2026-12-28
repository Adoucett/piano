"""Every note of a fixed set of performances, and what differs between two versions.

    python backend/tests/notes_dump.py OLD_TREE      # event by event, old against this one

Runs in either tree, so it uses only what both have.
"""
from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path.cwd()))

from backend.bandbox.arrange import arrange  # noqa: E402
from backend.bandbox.band import BandProcess  # noqa: E402
from backend.bandbox.songs import Library  # noqa: E402
from backend.engine.genres import GENRES  # noqa: E402
from backend.engine.style_reactive import Tweaks  # noqa: E402
from backend.tests.test_live_band import comping, rehearse  # noqa: E402
from backend.tests.test_same_notes import scenarios  # noqa: E402

# Real tunes, picked for what is in their chords: plain minor triads, altered
# dominants, 6/9s, slashes, sus, half-diminished.
TUNES = {"autumn-leaves": "medium-swing", "solar": "medium-swing", "misty": "ballad", "stella-by-starlight": "medium-swing", "blue-in-green": "ballad",
         "footprints": "jazz-waltz", "blue-bossa": "bossa", "wave": "bossa", "maiden-voyage": "funk", "nica-s-dream": "medium-swing"}


def everything() -> dict[str, list]:
    """``{name: [[state, events], ...]}``, bar by bar, with every musician's own dice."""
    out = {name: [d for _, d in bars] for name, bars in scenarios().items()}
    lib = Library()
    known = {s["id"] if isinstance(s, dict) else s[0] for s in lib.index()}
    for tune, genre in TUNES.items():
        if tune not in known or genre not in GENRES:
            continue
        g = GENRES[genre]
        chart = BandProcess()._chart(arrange(lib.get(tune), genre=genre))
        for how, notes, tweaks in (("alone", [], Tweaks(drive=True, energy=0.2)), ("with-him", comping(80), Tweaks())):
            bars = rehearse(notes, min(20, chart.length), chart, chart.hints, bpb=chart.beats_per_bar, bpm=g.bpm, genre=g, tweaks=tweaks)
            out[f"tune:{tune}:{how}"] = [[[st.bar_idx, st.bass, st.drums, st.fill, round(st.heat, 4)],
                                          sorted([e.channel_kind, e.pitch, e.velocity, e.t_offset_ms, e.duration_ms, e.layer] for e in evs)] for st, evs in bars]
    return out


def compare(old: dict[str, list], new: dict[str, list]) -> list[dict]:
    """For every scenario that changed: which bars, and how many notes of which instrument."""
    out = []
    for name in sorted(old.keys() | new.keys()):
        a, b = old.get(name, []), new.get(name, [])
        bars, moved, before = [], Counter(), 0
        for i in range(max(len(a), len(b))):
            x, y = (Counter(tuple(e) for e in t[i][-1]) if i < len(t) else Counter() for t in (a, b))
            before += sum(x.values())
            if x != y:
                bars.append(i)
                for sign, only in (("-", x - y), ("+", y - x)):
                    for e, n in only.items():
                        moved[sign + e[0]] += n
        if bars:
            out.append({"scenario": name, "bars": bars, "of": len(b), "notes_before": before, "changed": dict(sorted(moved.items()))})
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["--dump"]:
        print(json.dumps(everything()))
    else:
        old = json.loads(subprocess.run([sys.executable, str(Path(__file__).resolve()), "--dump"], cwd=sys.argv[1], check=True, capture_output=True, text=True).stdout)
        new = json.loads(json.dumps(everything()))
        changed = compare(old, new)
        print(f"{len(new)} performances, {len(new) - len(changed)} the same note for note")
        for c in changed:
            print(json.dumps(c))
