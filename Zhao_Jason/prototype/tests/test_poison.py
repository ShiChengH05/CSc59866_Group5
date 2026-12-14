"""T11 (added in Assignment 6): an event whose analysis always fails is retried a bounded number of
times and then shown as `stuck`, instead of looping forever.

Before Assignment 6 the worker requeued a failed message immediately, with no limit. Now it rejects
the message without requeue; the reconciler re-sends the still-unanalyzed event at most 5 times and
then marks it stuck. Short sweep settings keep the test fast (they do not change the logic).
"""

import pathlib
import time

import common as c
import fixtures as fx
import stack

INTERVAL, THRESHOLD = "1", "2"


def test_t11_failing_event_marked_stuck(record):
    s = stack.Stack("t11_poison", intake_env={"SWEEP_INTERVAL_S": INTERVAL, "SWEEP_THRESHOLD_S": THRESHOLD},
                    worker_env={"FAIL_IDS": "E2"}).start_all()
    try:
        for e in fx.F_A:
            stack.send(e)
        became_stuck = stack.wait_until(lambda: stack.summary()["event_status"].get("E2") == "stuck",
                                        timeout=60, step=0.5)
        time.sleep(3 * float(THRESHOLD) + 2)                 # would show more attempts if it kept looping
        summ = stack.summary()
        with c.db_connect(autocommit=True) as conn:
            resend_count, stuck = conn.execute("SELECT resend_count, stuck FROM outbox WHERE event_id='E2'").fetchone()
        log = (pathlib.Path(stack.LOG_DIR) / "t11_poison_worker.log").read_text()
        rejected = log.count("REJECTED E2")
        html = stack.requests.get(f"{stack.DASHBOARD}/dashboard", headers=stack.INSTRUCTOR, timeout=10).text
    finally:
        s.stop_all()
    observed = {"event_status": summ["event_status"], "flags": summ["flags"],
                "flagged_students": summ["flagged_students"], "E2_resend_count": resend_count,
                "E2_stuck": stuck, "worker_rejections_of_E2": rejected,
                "dashboard_shows_stuck": ">stuck<" in html}
    record("T11_failing_event_stuck", {
        "setup": f"F-A with the worker's FAIL_IDS=E2 (analysis of E2 always fails). Sweep every {INTERVAL} s, "
                 f"threshold {THRESHOLD} s, re-send limit 5.",
        "expected": {"event_status": {"E1": "analyzed", "E2": "stuck", "E3": "analyzed"},
                     "E2_resend_count": 5, "worker_rejections_of_E2": 6, "flags": 1},
        "observed": observed})
    assert became_stuck and stuck and resend_count == c.RESEND_LIMIT
    assert rejected == 1 + c.RESEND_LIMIT                    # first delivery + 5 re-sends, then no more
    assert summ["event_status"] == {"E1": "analyzed", "E2": "stuck", "E3": "analyzed"}
    assert observed["dashboard_shows_stuck"]
