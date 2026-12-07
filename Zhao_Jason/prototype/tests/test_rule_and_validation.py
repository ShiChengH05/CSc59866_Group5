"""T2 (rule R1, unit level) and part of T8 (input validation). No services needed."""

from datetime import datetime, timedelta, timezone

import common as c
from intake import validate

B = datetime(2026, 1, 15, 10, 0, 0, tzinfo=timezone.utc)
s = lambda *secs: [B + timedelta(seconds=x) for x in secs]


def test_r1_fixtures():
    assert c.r1_flag(s(0, 240, 480))              # F-A: flag
    assert not c.r1_flag(s(0, 300, 660))          # F-B: 660 s span, no flag
    assert c.r1_flag(s(0, 300, 600))              # F-D: exactly 600 s, flag (inclusive)
    assert not c.r1_flag(s(0, 300, 601))          # F-E: 601 s, no flag
    assert not c.r1_flag(s(0, 240))               # only two requests


def test_r1_order_independent():
    # Same events in any order give the same answer (two-sided window fix from Assignment 4).
    assert c.r1_flag(s(480, 0, 240)) and c.r1_flag(s(240, 480, 0))


def test_validation_rejects_bad_input():
    good = {"event_id": "G003", "student_id": "G-S1", "session_id": "sess-1",
            "occurred_at": "2026-01-15T10:08:00Z", "event_type": "full_solution_request", "text": "x"}
    assert validate(good) is None
    assert validate({k: v for k, v in good.items() if k != "event_id"}) == ("missing_field", "event_id")
    assert validate({**good, "event_type": "give_me_code"}) == ("invalid_value", "event_type")
    assert validate({**good, "text": "x" * 2001}) == ("too_long", "text")
    assert validate({**good, "occurred_at": "yesterday"}) == ("invalid_value", "occurred_at")
