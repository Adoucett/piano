"""The comparison lab: one take, several bands, measured and saved to judge by ear."""
from __future__ import annotations

from pathlib import Path

from backend.bandbox.replay import compare_setups, metrics
from backend.tests.test_output_safety import BUSY, record


def test_metrics_describe_a_take():
    _, take = record(BUSY, 24)
    m = metrics(take)
    assert m["bars"] >= 20 and m["notes_per_bar"] > 0
    assert m["by_slot"] and all(0 <= v for v in m["by_slot"].values())
    assert m["out_of_harmony"] is None or 0 <= m["out_of_harmony"] <= 1
    assert m["clash_per_bar"] >= 0 and m["late_p99"] is not None


def test_compare_setups_runs_several_bands_and_saves_midi(tmp_path: Path):
    _, take = record(BUSY, 24)
    result = compare_setups(take, {"as-is": {}, "interplay-on": {"interplay": True}}, tmp_path)
    assert set(result) == {"recorded", "as-is", "interplay-on"}
    for name in ("as-is", "interplay-on"):
        assert Path(result[name]["saved"]).exists()
        assert result[name]["metrics"]["notes_per_bar"] > 0
    assert result["as-is"]["report"]["exact"]            # nothing changed: the same notes
    assert result["interplay-on"]["report"]["changed"]   # a different band, measured side by side
