"""T10, the selected adverse test: lost queue messages recovered by the reconciler.

Uses real RabbitMQ. The worker's DROP_IDS hook acknowledges the first delivery of 10 chosen
messages without processing them, so the broker deletes them: a controlled lost message.

Timeline (realistic): each flagged student's first two requests are analyzed before their
third request arrives. Losing that third message (G003 for G-S1, G008 for G-S2) then hides the flag.

Settings: T10_SWEEP_INTERVAL_S (default 10), T10_SWEEP_THRESHOLD_S (default 30),
          T10_RECOVERY_LIMIT_S (default 60, the Q5 target).
"""

import json
import os
import time

import pika

import common as c
import fixtures as fx
import stack

INTERVAL = os.environ.get("T10_SWEEP_INTERVAL_S", "10")
THRESHOLD = os.environ.get("T10_SWEEP_THRESHOLD_S", "30")
LIMIT = float(os.environ.get("T10_RECOVERY_LIMIT_S", "60"))
THIRD = {"G003", "G008", "G013", "G018", "G023"}          # third request of G-S1..G-S5


def send_in_two_phases():
    first = [e for e in fx.F_G if e["event_id"] not in THIRD]
    codes = [stack.send(e).status_code for e in first]
    stack.wait_until(lambda: stack.db_counts()["processed_events"] >= len(first) - 8, timeout=20)
    time.sleep(2)                                           # earlier requests analyzed first
    codes += [stack.send(e).status_code for e in fx.F_G if e["event_id"] in THIRD]
    return codes


def state():
    s = stack.summary()
    pending = sorted(k for k, v in s["event_status"].items() if v != "analyzed")
    return {"analyzed": s["status"].get("analyzed", 0), "pending": pending,
            "flags": s["flags"], "flagged_students": s["flagged_students"]}


def recovery_seconds():
    with c.db_connect(autocommit=True) as conn:
        rows = conn.execute(
            "SELECT o.event_id, extract(epoch FROM p.processed_at - o.published_at), o.resend_count "
            "FROM outbox o JOIN processed_events p USING (event_id) WHERE o.event_id = ANY(%s) "
            "ORDER BY o.event_id", (fx.LOST_FJ,)).fetchall()
    return {eid: {"seconds": round(float(sec), 2), "resend_count": n} for eid, sec, n in rows}


def test_t10_lost_messages_recovered(record):
    s = stack.Stack("t10_sweep", intake_env={"RECONCILER_ENABLED": "1", "SWEEP_INTERVAL_S": INTERVAL,
                                             "SWEEP_THRESHOLD_S": THRESHOLD},
                    worker_env={"DROP_IDS": ",".join(fx.LOST_FJ)}).start_all()
    try:
        t0 = time.time()
        codes = send_in_two_phases()
        stack.wait_until(lambda: len(state()["pending"]) <= 10 and state()["analyzed"] >= 90, timeout=15)
        before = {**state(), "seconds_since_start": round(time.time() - t0, 1)}
        recovered = stack.wait_until(lambda: state()["analyzed"] == 100, timeout=LIMIT + 30, step=1)
        after = {**state(), "seconds_since_start": round(time.time() - t0, 1)}
        rec = recovery_seconds()
        # A late duplicate: publish a second copy of G003 straight to the queue.
        conn = pika.BlockingConnection(pika.URLParameters(c.RABBITMQ_URL))
        conn.channel().basic_publish("", c.QUEUE, json.dumps({"event_id": "G003"}),
                                     pika.BasicProperties(delivery_mode=2))
        conn.close()
        time.sleep(3)
        counts = stack.db_counts()
    finally:
        s.stop_all()
    observed = {"responses_202": codes.count(202), "responses_other": len(codes) - codes.count(202),
                "after_queue_drained": before, "after_recovery": after,
                "recovery_seconds_per_lost_event": rec,
                "max_recovery_seconds": max(v["seconds"] for v in rec.values()) if rec else None,
                "after_late_duplicate_of_G003": counts}
    record("T10_lost_messages_with_reconciler", {
        "setup": f"Real RabbitMQ. F-J: 100 events from 20 students; worker drops the first delivery of "
                 f"{fx.LOST_FJ}. Reconciler on: sweep every {INTERVAL} s, threshold {THRESHOLD} s. "
                 f"Each student's third request is sent after the first two are analyzed.",
        "expected": {"after_queue_drained": {"analyzed": 90, "pending": sorted(fx.LOST_FJ), "flags": 3},
                     "after_recovery": {"analyzed": 100, "pending": [], "flags": 5,
                                        "flagged_students": fx.EXPECTED_FLAGS_FG},
                     "max_recovery_seconds": f"<= {LIMIT}",
                     "after_late_duplicate_of_G003": {"processed_events": 100, "max_rows_per_event": 1}},
        "observed": observed})
    assert observed["responses_202"] == 100
    assert before["pending"] == sorted(fx.LOST_FJ) and before["flags"] == 3
    assert recovered and after["flags"] == 5 and after["flagged_students"] == fx.EXPECTED_FLAGS_FG
    assert observed["max_recovery_seconds"] <= LIMIT
    assert counts["processed_events"] == 100 and counts["max_rows_per_event"] == 1


def test_t10_baseline_without_reconciler(record):
    wait = float(THRESHOLD) + 2 * float(INTERVAL) + 10
    s = stack.Stack("t10_baseline", intake_env={"RECONCILER_ENABLED": "0"},
                    worker_env={"DROP_IDS": ",".join(fx.LOST_FJ)}).start_all()
    try:
        codes = send_in_two_phases()
        time.sleep(wait)
        after = state()
    finally:
        s.stop_all()
    record("T10_baseline_queue_only", {
        "setup": f"Same as T10 but reconciler off (queue-only baseline). Waited {wait:.0f} s, longer than "
                 f"the reconciler run needed.",
        "expected": {"analyzed": 90, "pending": sorted(fx.LOST_FJ), "flags": 3},
        "observed": {"responses_202": codes.count(202), **after}})
    assert after["analyzed"] == 90 and after["pending"] == sorted(fx.LOST_FJ) and after["flags"] == 3
