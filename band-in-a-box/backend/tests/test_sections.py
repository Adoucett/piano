"""Tests for the iRealPro sections parser + SongForm iterator."""
from __future__ import annotations

import pytest

from backend.analysis.sections import parse_irealpro_sections
from backend.analysis.song_form import SongForm


# ---------------------------------------------------------------------------
# parse_irealpro_sections
# ---------------------------------------------------------------------------


def test_simple_repeat():
    cs = "{*AT44C |F |G |C}"
    sects = parse_irealpro_sections(cs)
    kinds = [(s.kind, s.bar, s.value) for s in sects]
    assert ("open_repeat", 0, "{") in kinds
    assert ("rehearsal_letter", 0, "A") in kinds
    assert ("close_repeat", 3, "}") in kinds


def test_repeat_count_override():
    cs = "{C |F<3x>}"
    sects = parse_irealpro_sections(cs)
    closes = [s for s in sects if s.kind == "close_repeat"]
    assert len(closes) == 1
    assert closes[0].repeats == 3


def test_first_second_endings():
    cs = "{C |F |N1G |C} |N2Am"
    sects = parse_irealpro_sections(cs)
    endings = [(s.bar, s.value) for s in sects if s.kind == "ending"]
    assert (2, "1") in endings
    assert (4, "2") in endings


def test_section_letters_align_with_flat_measures():
    cs = "{*AT44C |F |G |C}[*BAm |Dm |G |Em]"
    sects = parse_irealpro_sections(cs)
    letters = [(s.bar, s.value) for s in sects if s.kind == "rehearsal_letter"]
    assert (0, "A") in letters
    assert (4, "B") in letters


def test_dc_al_coda_marker():
    cs = "[*AT44C Q|F |G ][*BAm |Dm <D.C. al Coda>|G ]Q|C"
    sects = parse_irealpro_sections(cs)
    staff = [s for s in sects if s.kind == "staff_text"]
    assert any("D.C. al Coda" in s.value for s in staff)
    coda = [s for s in sects if s.kind == "coda"]
    assert len(coda) >= 2


def test_fine_marker():
    cs = "{*AT44C |F |G<Fine> |C}"
    sects = parse_irealpro_sections(cs)
    fine = [s for s in sects if s.kind == "staff_text" and s.value == "Fine"]
    assert len(fine) == 1
    assert fine[0].bar == 2


# ---------------------------------------------------------------------------
# SongForm.iter_form
# ---------------------------------------------------------------------------


def _form_chords(measures, sections) -> list[str]:
    return [fb.chord for fb in SongForm(measures, sections).iter_form()]


def test_form_simple_repeat_a_b():
    """{ A | B } should iterate A, B, A, B (default 2 repeats)."""
    sects = parse_irealpro_sections("{A |B}")
    measures = ["A", "B"]
    assert _form_chords(measures, sects) == ["A", "B", "A", "B"]


def test_form_first_second_ending():
    """{ A | N1 B } N2 C should iterate A, B, A, C."""
    sects = parse_irealpro_sections("{A |N1B} |N2C")
    measures = ["A", "B", "C"]
    chords = _form_chords(measures, sects)
    assert chords == ["A", "B", "A", "C"]


def test_form_three_endings():
    """{ A | N1 B } N2 C |N3 D should iterate A, B, A, C - the N3 stays
    unreached unless explicitly forced (e.g. via D.C. al 3rd ending)."""
    sects = parse_irealpro_sections("{A |N1B} |N2C |N3D")
    measures = ["A", "B", "C", "D"]
    chords = _form_chords(measures, sects)
    # Default 2-pass repeat: 1st pass = A B; 2nd pass = A C.
    assert chords == ["A", "B", "A", "C"]


def test_form_no_sections_just_loops_once():
    """No sections: iterate the flat measures once."""
    sects = []
    measures = ["A", "B", "C", "D"]
    assert _form_chords(measures, sects) == ["A", "B", "C", "D"]


def test_form_nested_open_close_count_3():
    """{ A | B<3x> } -> A B A B A B."""
    sects = parse_irealpro_sections("{A |B<3x>}")
    measures = ["A", "B"]
    assert _form_chords(measures, sects) == ["A", "B", "A", "B", "A", "B"]


def test_form_dc_al_fine():
    """D.C. al Fine: jump back, stop at Fine."""
    cs = "[A |B<Fine> ][C |D<D.C. al Fine>]"
    sects = parse_irealpro_sections(cs)
    measures = ["A", "B", "C", "D"]
    chords = _form_chords(measures, sects)
    # First pass: A, B, C, D. Then D.C. al Fine -> jump to A, stop at Fine (B).
    assert chords == ["A", "B", "C", "D", "A", "B"]


def test_form_dc_al_coda():
    """D.C. al Coda: jump back, jump to next Q on the way out, play coda."""
    cs = "[A |B Q|C ][D |E <D.C. al Coda>]Q|F"
    sects = parse_irealpro_sections(cs)
    # 6 measures: A B C D E F. Q marks attached to the bar BEFORE which
    # the coda jump fires (bar 1 + bar 5).
    measures = ["A", "B", "C", "D", "E", "F"]
    chords = _form_chords(measures, sects)
    # First pass plays through to E. D.C. al Coda jumps back to 0 (A),
    # walks until first Q (bar 1, attached to B) and leaps to next Q at
    # bar 5 (attached to F). Coda plays F.
    assert chords[:5] == ["A", "B", "C", "D", "E"]
    assert chords[-1] == "F"
    # And the coda did fire (we don't replay the full form again).
    assert len(chords) <= 8


def test_form_safety_cap_on_runaway():
    """Pathological input with mismatched repeats shouldn't infinite-loop."""
    # An open repeat with no close: should still terminate.
    sects = parse_irealpro_sections("{A |B |C")
    measures = ["A", "B", "C"]
    chords = _form_chords(measures, sects)
    assert len(chords) <= 4096  # respects MAX_FORM_BARS


def test_form_lookahead():
    """Lookahead returns chord N bars from the start of the form."""
    sects = parse_irealpro_sections("{A |B}")
    measures = ["A", "B"]
    form = SongForm(measures, sects)
    assert form.lookahead(0) == "A"
    assert form.lookahead(1) == "B"
    assert form.lookahead(2) == "A"
    assert form.lookahead(3) == "B"


# ---------------------------------------------------------------------------
# Integration smoke: parse a real iRealPro chord_string
# ---------------------------------------------------------------------------


def test_real_walkin_thing_or_alice_in_wonderland():
    """Smoke test against a real song with D.C. / endings. Uses the bundled
    catalog if present; otherwise marked xfail."""
    pytest.importorskip("pyRealParser")
    from pyRealParser import Tune
    from pathlib import Path
    import re
    import io
    import contextlib

    rtf = Path(__file__).resolve().parents[2] / "data" / "jazz1460.txt.rtf"
    if not rtf.exists():
        pytest.skip("bundled iRealPro RTF not found")

    text = rtf.read_text(errors="ignore")
    m = re.search(r"irealb://[^\s}]+", text, re.DOTALL)
    assert m, "iRealPro URL not found in RTF"
    url = m.group(0).rstrip("}").strip()
    with contextlib.redirect_stdout(io.StringIO()):
        tunes = Tune.parse_ireal_url(url)

    targets = ("Alice In Wonderland", "Cheek To Cheek", "Caravan")
    found = 0
    for t in tunes:
        if t.title in targets:
            found += 1
            sects = parse_irealpro_sections(t.chord_string)
            assert sects, f"no sections parsed for {t.title}"
            # Every mark's bar must be within the flat measure range.
            for sm in sects:
                assert 0 <= sm.bar <= len(t.measures_as_strings)
            # Iter the form - confirm it terminates with sane size.
            form = SongForm(t.measures_as_strings, sects)
            chords = list(form.iter_form())
            assert 0 < len(chords) <= 4096
    assert found > 0, "expected at least one target tune in the catalog"
