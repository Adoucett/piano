"""An optional, asynchronous musical director (experimental, off by default).

The idea: the fast musicians already decide every note; the director only shapes
the longer arc - a phrase, a chorus - and hands the band a small, bounded,
time-stamped set of intentions it *may* follow. It never plays a note and never
touches the transport, the chart, the key, the mixer or the MIDI output, and it
never runs on the real-time thread. Late, invalid or missing answers are ignored
and the band carries on exactly as it would without one.

This wave ships a deterministic, rule-based mock only, to prove the interface
before any language model is considered. No model, no network, no download.
Nothing in the band consumes its output yet: it is scaffolding, kept behind its
own switch (which is off), so the working trio is untouched.
"""
from .mock import Direction, Summary, clamp, decide
from .process import Director, run

__all__ = ["Direction", "Director", "Summary", "clamp", "decide", "run"]
