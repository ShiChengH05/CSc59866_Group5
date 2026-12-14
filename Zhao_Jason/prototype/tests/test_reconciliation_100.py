"""T6: 100-event reconciliation (Q1, scenarios A4 and A5). Sends F-G, resends 10 IDs, stops the
worker 3 times and kills the intake program (with its publisher) once, at fixed points. At the end
every accepted event must be analyzed exactly once: 0 missing, 0 repeated, 5 correct flags.

Senders follow the simulator's retry policy (same event_id, waiting 1, 2, 4, 8 s) when intake is
down. The sweep uses shorter settings (every 2 s, threshold 5 s) to keep the run short.
"""

import random
import time

import common as c
import fixtures as fx
import stack


def test_t6_reconciliation_100_events(record):
    rng = random.Random(42)
    resend = sorted(rng.sample([e["event_id"] for e in fx.F_G], 10))
    s = stack.Stack("t6_reconcile", intake_env={"SWEEP_INTERVAL_S": "2", "SWEEP_THRESHOLD_S": "5"}).start_all()
    log = []
    try:
        codes = {}
        for i, ev in enumerate(fx.F_G, start=1):
            if i in (20, 50, 80):
                s.stop("worker"); log.append(f"worker stopped before {ev['event_id']}")
            if i in (35, 65, 95):
                s.start_worker(); log.append(f"worker started before {ev['event_id']}")
            if i == 60:
                s.kill("intake"); log.append("intake (with publisher) killed before G060")
                s.start_intake(); log.append("intake restarted")
            codes[ev["event_id"]] = stack.send_with_retry(ev)
        repeat_codes = {eid: stack.send_with_retry(next(e for e in fx.F_G if e["event_id"] == eid)) for eid in resend}
        done = stack.wait_until(lambda: stack.db_counts()["processed_events"] == 100, timeout=90, step=1)
        time.sleep(2)
        counts = stack.db_counts()
        summ = stack.summary()
        with c.db_connect(autocommit=True) as conn:
            no_outbox = conn.execute("SELECT count(*) FROM events e LEFT JOIN outbox o USING (event_id) "
                                     "WHERE o.event_id IS NULL").fetchone()[0]
            accepted = {r[0] for r in conn.execute("SELECT event_id FROM events").fetchall()}
            analyzed = {r[0] for r in conn.execute("SELECT event_id FROM processed_events").fetchall()}
    finally:
        s.stop_all()
    sent = {e["event_id"] for e in fx.F_G}
    observed = {"first_send_status_counts": {str(k): list(codes.values()).count(k) for k in set(codes.values())},
                "resent_ids": resend, "resend_status": repeat_codes,
                "missing": sorted(sent - analyzed), "accepted_not_sent": sorted(accepted - sent),
                "events_without_outbox_row": no_outbox, **counts,
                "flagged_students": summ["flagged_students"], "fault_log": log}
    record("T6_reconciliation_100", {
        "setup": "F-G (100 events, 20 students); 10 IDs resent (seed 42); worker stopped 3 times and intake "
                 "killed once at fixed points; senders retry with the same event_id. Sweep every 2 s, "
                 "threshold 5 s.",
        "expected": {"events": 100, "processed_events": 100, "missing": [], "max_rows_per_event": 1,
                     "events_without_outbox_row": 0, "flagged_students": fx.EXPECTED_FLAGS_FG,
                     "resend_status": "200 for every resent ID"},
        "observed": observed})
    assert done and set(codes.values()) == {202}
    assert set(repeat_codes.values()) == {200}
    assert counts["events"] == 100 and counts["processed_events"] == 100 and counts["max_rows_per_event"] == 1
    assert observed["missing"] == [] and no_outbox == 0
    assert summ["flagged_students"] == fx.EXPECTED_FLAGS_FG
