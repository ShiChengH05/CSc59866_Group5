"""T2 on the running system: rule R1 with two workers sharing one queue (F3, C2).

F-A to F-E are sent in fixture order, then (from a fresh start) with each student's events in
reverse order. Expected in both runs: flags for S1 and S4 only, every event analyzed once.
"""

import fixtures as fx
import stack

FIXTURES = [fx.F_A, fx.F_B, fx.F_C, fx.F_D, fx.F_E]


def run(order):
    s = stack.Stack(f"t2_two_workers_{order}").start_all()
    s.start_worker("worker2")
    try:
        events = [e for f in FIXTURES for e in (f if order == "forward" else list(reversed(f)))]
        codes = [stack.send(e).status_code for e in events]
        stack.wait_until(lambda: stack.db_counts()["processed_events"] == len(events), timeout=20)
        counts, summ = stack.db_counts(), stack.summary()
        logs = {k: (stack.LOG_DIR / f"t2_two_workers_{order}_{k}.log").read_text() for k in ["worker", "worker2"]}
    finally:
        s.stop_all()
    return {"sent": len(events), "responses_202": codes.count(202), **counts,
            "flagged_students": summ["flagged_students"],
            "acks_per_worker": {k: v.count("ACK ") for k, v in logs.items()}}


def test_t2_rule_r1_with_two_workers(record):
    obs = {order: run(order) for order in ["forward", "reverse"]}
    record("T2_two_workers", {
        "setup": "Two workers on one queue. F-A to F-E (17 events) sent in fixture order, then from a fresh "
                 "start with each student's events reversed.",
        "expected": {"flagged_students": fx.EXPECTED_FLAGS_FA_FE, "processed_events": 17,
                     "max_rows_per_event": 1},
        "observed": obs})
    for o in obs.values():
        assert o["responses_202"] == o["sent"] == 17
        assert o["processed_events"] == 17 and o["max_rows_per_event"] == 1
        assert o["flagged_students"] == fx.EXPECTED_FLAGS_FA_FE
