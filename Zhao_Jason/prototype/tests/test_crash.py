"""T5: the worker crashes after committing its result and before acknowledging the message.

Real RabbitMQ. The worker's CRASH_AFTER_COMMIT hook makes it exit (os._exit(137)) right after the
database commit for one event, the first time it analyzes that event. The broker never receives the
acknowledgement, so it must deliver the message again when a worker reconnects. The restarted
worker keeps the same hook, so the test also shows the redelivery is recognized and not re-counted.

F-H: crash on E17 (S6 makes 3 requests)  -> exactly 1 E17 row, 1 flag.
F-I: crash on E22 (S7 makes 2 requests)  -> 2 rows, 0 flags (the naive design flagged S7 in E1).
"""

import pathlib
import time

import pytest

import common as c
import fixtures as fx
import stack


def run_case(name, events, crash_id, expected_rows, expected_flags):
    s = stack.Stack(f"t5_{name}", intake_env={"SWEEP_INTERVAL_S": "10", "SWEEP_THRESHOLD_S": "30"},
                    worker_env={"CRASH_AFTER_COMMIT": crash_id}).start_all()
    try:
        # Earlier events first, so the crash event is analyzed last (as fixtures F-H and F-I specify).
        codes = [stack.send(e).status_code for e in events[:-1]]
        stack.wait_until(lambda: stack.db_counts()["processed_events"] == len(events) - 1, timeout=10)
        codes.append(stack.send(events[-1]).status_code)
        crashed = stack.wait_until(lambda: s.exited("worker"), timeout=20, step=0.2)
        t_crash = time.time()
        with c.db_connect(autocommit=True) as conn:
            rows_after_crash = conn.execute("SELECT count(*) FROM processed_events WHERE event_id = %s",
                                            (crash_id,)).fetchone()[0]
        at_crash = {**stack.db_counts(), "crashed_event_rows": rows_after_crash,
                    "messages_waiting_in_queue": stack.queue_depth()}
        s.procs.pop("worker", None)
        s.start_worker()                                    # same settings, including the crash hook
        settled = stack.wait_until(lambda: stack.queue_depth() == 0 and "DUPLICATE" in log_text(name), timeout=20)
        redelivery_s = round(time.time() - t_crash, 2)
        time.sleep(1)
        with c.db_connect(autocommit=True) as conn:
            rows_final = conn.execute("SELECT count(*) FROM processed_events WHERE event_id = %s",
                                      (crash_id,)).fetchone()[0]
        final = {**stack.db_counts(), "crashed_event_rows": rows_final,
                 "messages_waiting_in_queue": stack.queue_depth(),
                 "flagged_students": stack.summary()["flagged_students"]}
        worker_log_lines = [l.split(" ", 2)[-1] for l in log_text(name).splitlines()
                            if crash_id in l or "STARTED" in l]
    finally:
        s.stop_all()
    return {"responses": codes, "worker_exited_with_crash": crashed, "state_at_crash": at_crash,
            "state_after_restart": final, "seconds_from_crash_to_redelivery_handled": redelivery_s,
            "settled": settled, "worker_log": worker_log_lines,
            "expected": {"crashed_event_rows": 1, "processed_events": expected_rows, "flags": expected_flags,
                         "messages_waiting_in_queue": 0, "max_rows_per_event": 1}}


def log_text(name):
    p = pathlib.Path(stack.LOG_DIR) / f"t5_{name}_worker.log"
    return p.read_text() if p.exists() else ""


@pytest.mark.parametrize("name,events,crash_id,rows,flags", [
    ("FH", fx.F_H, "E17", 3, 1),
    ("FI", fx.F_I, "E22", 2, 0),
])
def test_t5_crash_after_commit_before_ack(name, events, crash_id, rows, flags, record):
    obs = run_case(name, events, crash_id, rows, flags)
    record(f"T5_crash_{name}", {
        "setup": f"Real RabbitMQ. Fixture {name.replace('F', 'F-', 1)}; the worker exits right after committing "
                 f"{crash_id} and before acknowledging it. The worker is then restarted with the same hook.",
        "observed": obs})
    assert obs["worker_exited_with_crash"], "worker did not crash at the hook"
    assert obs["state_at_crash"]["crashed_event_rows"] == 1          # the commit happened
    assert obs["state_at_crash"]["messages_waiting_in_queue"] == 1   # the unacknowledged message came back
    final = obs["state_after_restart"]
    assert obs["settled"]
    assert final["crashed_event_rows"] == 1 and final["processed_events"] == rows
    assert final["flags"] == flags and final["max_rows_per_event"] == 1
    assert final["messages_waiting_in_queue"] == 0
