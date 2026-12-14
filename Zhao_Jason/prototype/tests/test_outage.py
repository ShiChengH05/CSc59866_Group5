"""T4: worker outage (Q2, scenario A5). Events sent while the worker is stopped are kept and
analyzed after it restarts, within 60 s, with nothing lost."""

import time

import fixtures as fx
import stack


def test_t4_worker_outage(record):
    s = stack.Stack("t4_outage").start_all()
    try:
        s.stop("worker")                                     # analysis down
        codes = [stack.send(e).status_code for e in fx.F_A]
        time.sleep(3)
        during = stack.summary()
        waiting = stack.queue_depth()
        t_restart = time.time()
        s.start_worker()
        done = stack.wait_until(lambda: stack.summary()["status"].get("analyzed", 0) == 3, timeout=60, step=0.2)
        seconds = round(time.time() - t_restart, 2)
        after = stack.summary()
        counts = stack.db_counts()
    finally:
        s.stop_all()
    observed = {"responses": codes,
                "while_stopped": {"status": during["status"], "flags": during["flags"], "messages_waiting": waiting},
                "after_restart": {"status": after["status"], "flags": after["flags"],
                                  "flagged_students": after["flagged_students"]},
                "seconds_from_restart_to_all_analyzed": seconds,
                "note": "includes the harness's fixed 1.5 s wait while the worker connects",
                "counts": counts}
    record("T4_worker_outage", {
        "setup": "Stop the worker. Send F-A (E1, E2, E3 for S1). Check the dashboard. Start the worker.",
        "expected": {"responses": [202, 202, 202],
                     "while_stopped": {"status": {"pending analysis": 3}, "flags": 0},
                     "after_restart": {"status": {"analyzed": 3}, "flags": 1}, "seconds": "<= 60"},
        "observed": observed})
    assert codes == [202, 202, 202]
    assert during["status"] == {"pending analysis": 3} and during["flags"] == 0
    assert done and after["flags"] == 1 and seconds <= 60
    assert counts["max_rows_per_event"] == 1
