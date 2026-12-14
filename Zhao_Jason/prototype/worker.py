"""Analysis worker: consumes event IDs from RabbitMQ and applies rule R1 (PROCESS_MESSAGE).

Run:  python worker.py
Test-only settings (environment variables):
    DROP_IDS              comma-separated event IDs whose FIRST delivery is acknowledged without
                          processing, so the broker deletes it: a controlled lost message
    CRASH_AFTER_COMMIT    event ID; the first time the worker analyzes it, the worker exits right
                          after committing and before the ack (a redelivery is then handled normally)
    FAIL_IDS              comma-separated event IDs whose analysis always raises an error: a
                          "poison" event that can never be processed

Failure handling (changed in Assignment 6): a message whose analysis fails is rejected WITHOUT
requeue, instead of being requeued forever. The event stays saved and unanalyzed, so the
reconciler re-sends it after the sweep threshold, at most RESEND_LIMIT (5) times, and then marks
it `stuck`, which the dashboard shows. The database, not a dead-letter queue, keeps the record.
"""

import json
import os
import sys

import psycopg

import common as c

log = c.get_logger("worker")
DROP_IDS = {x.strip() for x in os.environ.get("DROP_IDS", "").split(",") if x.strip()}
CRASH_AFTER_COMMIT = os.environ.get("CRASH_AFTER_COMMIT", "")
FAIL_IDS = {x.strip() for x in os.environ.get("FAIL_IDS", "").split(",") if x.strip()}
dropped: set[str] = set()


class AlreadyDone(Exception):
    pass


def process(conn: psycopg.Connection, event_id: str) -> str:
    """One transaction: record processed_events and any R1 flag. Returns what happened."""
    if event_id in FAIL_IDS:
        raise RuntimeError(f"test hook: analysis of {event_id} always fails")
    try:
        with conn.transaction():
            cur = conn.execute("INSERT INTO processed_events(event_id) VALUES (%s) "
                               "ON CONFLICT (event_id) DO NOTHING", (event_id,))
            if cur.rowcount == 0:
                raise AlreadyDone()
            row = conn.execute("SELECT student_id, session_id, occurred_at, event_type FROM events "
                               "WHERE event_id = %s", (event_id,)).fetchone()
            if row is None:
                raise ValueError(f"no saved event {event_id}")
            student, session, t, etype = row
            result = "processed"
            c.simulated_analysis_cost()
            if etype == "full_solution_request":
                times = [r[0] for r in conn.execute(
                    "SELECT occurred_at FROM events WHERE student_id = %s AND session_id = %s "
                    "AND event_type = 'full_solution_request' "
                    "AND occurred_at BETWEEN %s - make_interval(secs => %s) AND %s + make_interval(secs => %s)",
                    (student, session, t, c.WINDOW_SECONDS, t, c.WINDOW_SECONDS)).fetchall()]
                if c.r1_flag(times):
                    cur = conn.execute(
                        "INSERT INTO flags(student_id, session_id, rule_id, trigger_event_id, reason) "
                        "VALUES (%s, %s, 'R1', %s, %s) ON CONFLICT (student_id, session_id, rule_id) DO NOTHING",
                        (student, session, event_id, c.REASON))
                    if cur.rowcount == 1:
                        result = f"processed, FLAGGED {student}"
        return result
    except AlreadyDone:
        return "DUPLICATE ignored"


def main() -> None:
    db = {"conn": c.db_connect()}
    conn_mq, ch = c.amqp_channel()
    ch.basic_qos(prefetch_count=1)
    log.info("STARTED drop_ids=%s crash_after_commit=%s fail_ids=%s", sorted(DROP_IDS),
             CRASH_AFTER_COMMIT or "-", sorted(FAIL_IDS))

    def on_message(channel, method, _props, body):
        event_id = json.loads(body)["event_id"]
        if event_id in DROP_IDS and event_id not in dropped:
            dropped.add(event_id)
            channel.basic_ack(method.delivery_tag)          # broker deletes it: the message is lost
            log.info("DROPPED %s (test hook: simulated lost message)", event_id)
            return
        try:
            if db["conn"].closed or db["conn"].broken:
                db["conn"] = c.db_connect()                 # database restarted: reconnect
            outcome = process(db["conn"], event_id)
        except Exception as e:
            # Reject without requeue: no endless redelivery loop. The event is still saved and
            # unanalyzed, so the reconciler re-sends it later (at most 5 times, then `stuck`).
            channel.basic_nack(method.delivery_tag, requeue=False)
            log.info("REJECTED %s (%s); left for the reconciler", event_id, e)
            return
        if event_id == CRASH_AFTER_COMMIT and outcome.startswith("processed"):
            log.info("CRASH after commit, before ack: %s", event_id)
            sys.stdout.flush()
            os._exit(137)
        channel.basic_ack(method.delivery_tag)
        log.info("ACK %s %s", event_id, outcome)

    ch.basic_consume(queue=c.QUEUE, on_message_callback=on_message)
    ch.start_consuming()


if __name__ == "__main__":
    main()
