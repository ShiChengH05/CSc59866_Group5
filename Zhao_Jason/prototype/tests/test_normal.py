"""T1 normal operation and T3 retry after a lost reply. Needs PostgreSQL and RabbitMQ running."""

import time

import pytest
import requests

import fixtures as fx
import stack


@pytest.fixture
def running():
    s = stack.Stack("normal").start_all()
    yield s
    s.stop_all()


def test_t1_normal_operation(running, record):
    expected = {"responses": [202, 202, 202], "events": 3, "outbox": 3, "processed_events": 3,
                "flags": 1, "flagged_students": ["S1"], "dashboard_status": {"analyzed": 3}}
    t0 = time.time()
    responses = [stack.send(ev) for ev in fx.F_A]
    analyzed = stack.wait_until(lambda: stack.db_counts()["processed_events"] == 3, timeout=5)
    elapsed = round(time.time() - t0, 3)
    counts, summary = stack.db_counts(), stack.summary()
    html = requests.get(f"{stack.DASHBOARD}/dashboard", headers=stack.INSTRUCTOR, timeout=10).text
    observed = {"responses": [r.status_code for r in responses], "reply_body": responses[0].json(),
                **counts, "flagged_students": summary["flagged_students"],
                "dashboard_status": summary["status"], "seconds_to_all_analyzed": elapsed,
                "dashboard_shows_review_sentence": "Review suggested. This is not a finding of misconduct." in html}
    record("T1_normal", {"setup": "Fresh database and queue; intake, worker, dashboard running. Send F-A: "
                                  "S1 sends E1 10:00, E2 10:04, E3 10:08 (full-solution requests).",
                         "expected": expected, "observed": observed})
    assert analyzed
    assert observed["responses"] == expected["responses"]
    for k in ["events", "outbox", "processed_events", "flags"]:
        assert counts[k] == expected[k]
    assert summary["flagged_students"] == ["S1"] and summary["status"] == {"analyzed": 3}
    assert observed["dashboard_shows_review_sentence"]


def test_t3_retry_after_lost_reply(running, record):
    ev = fx.event("G003", "G-S1", fx.BASE)
    first = stack.send(ev)                        # the reply is treated as lost by ignoring it
    retries = [stack.send(ev) for _ in range(5)]
    changed = stack.send({**ev, "text": "Explain loops"})
    with stack.c.db_connect(autocommit=True) as conn:
        rows = conn.execute("SELECT count(*) FROM events WHERE event_id='G003'").fetchone()[0]
        outbox = conn.execute("SELECT count(*) FROM outbox WHERE event_id='G003'").fetchone()[0]
    observed = {"first": first.status_code, "retries": [r.status_code for r in retries],
                "retry_bodies_equal_first": all(r.json() == first.json() for r in retries),
                "changed_content": changed.status_code, "changed_body": changed.json(),
                "events_rows": rows, "outbox_rows": outbox}
    record("T3_retry_lost_reply", {"setup": "Send G003, ignore the reply, resend identical G003 5 times, "
                                            "then send G003 with different text.",
                                   "expected": {"first": 202, "retries": [200] * 5, "changed_content": 409,
                                                "events_rows": 1, "outbox_rows": 1},
                                   "observed": observed})
    assert first.status_code == 202 and observed["retries"] == [200] * 5
    assert observed["retry_bodies_equal_first"] and changed.status_code == 409
    assert rows == 1 and outbox == 1
