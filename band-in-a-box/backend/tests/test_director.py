"""The optional musical director: a deterministic mock, bounded and reproducible."""
from __future__ import annotations

import json

from backend.director import Direction, Director, Summary, decide, run


def test_the_mock_is_deterministic_and_bounded():
    s = Summary(bar=8, energy=0.9, density="rising", form_left=6, register="upper")
    a, b = decide(s), decide(s)
    assert a == b                                        # same summary, same direction (for replays)
    assert a.intent == "build_toward_climax"
    assert a.valid_from_bar == 9 and a.expires_after_bar == 9 + 6 - 1
    assert 0.0 <= a.bass_density <= 1.0 and 0.0 <= a.drums_energy <= 1.0
    assert a.avoid_player_register                       # busy, up in his register: stay out of his way
    assert decide(Summary(bar=0, energy=0.1, density="falling")).intent == "cool_down"
    assert decide(Summary(bar=0, energy=0.5)).intent == "steady"


def test_an_untrusted_direction_is_clamped_to_safe_values():
    wild = Direction.from_dict({"valid_from_bar": 2, "expires_after_bar": 10, "intent": "destroy_everything",
                                "bass_density": 9.0, "drums_energy": -3, "motif_reference": -5})
    assert wild.intent == "steady"                       # an unknown intent falls back
    assert wild.bass_density == 1.0 and wild.drums_energy == 0.0 and wild.motif_reference == 0
    assert wild.active_at(2) and wild.active_at(10) and not wild.active_at(11)


def test_the_core_loop_turns_summaries_into_directions():
    outbox: list[str] = []
    inbox = iter([json.dumps(Summary(bar=4, energy=0.8).as_dict()), "", "not json", json.dumps(Summary(bar=20).as_dict())])
    run(lambda: next(inbox, None), outbox.append)
    directions = [Direction.from_dict(json.loads(line)) for line in outbox]
    assert len(directions) == 2                          # the blank and the junk were skipped
    assert directions[0].valid_from_bar == 5 and directions[0].intent == "build_toward_climax"


def test_the_handle_offers_a_direction_only_while_it_is_in_date():
    d = Director()
    assert not d.on and d.active(5) is None              # nothing started: the band plays for itself
    d._current = decide(Summary(bar=4, energy=0.2, density="falling", form_left=8))
    assert d.active(5) is not None and d.active(5).intent == "cool_down"
    assert d.active(999) is None                         # expired: fall back, no waiting on it
