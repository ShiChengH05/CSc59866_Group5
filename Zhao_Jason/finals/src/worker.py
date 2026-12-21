"""Analysis worker: PROCESS_MESSAGE (Section 7).

    python worker.py                 (normally started by run_demo.py)

For each message: in ONE transaction, record the event in processed_events (the duplicate guard),
apply rule R1 to the SAVED events of that student within 600 s before and after this one, and save
at most one flag; then acknowledge the message. A repeat of an already-analyzed event is ignored.

Demo-only fault injection: event IDs listed in the test_drops table have their first delivery
acknowledged WITHOUT processing, so the message is gone, exactly like a message lost in transit.
"""
import time

import config
import store


def r1_met(times):
    times = sorted(times)
    return any(times[i + config.THRESHOLD - 1] - times[i] <= config.WINDOW_SECONDS
               for i in range(len(times) - config.THRESHOLD + 1))


def process(conn, event_id):
    conn.execute("BEGIN IMMEDIATE")
    try:
        cur = conn.execute("INSERT OR IGNORE INTO processed_events VALUES (?, ?)", (event_id, store.now()))
        if cur.rowcount == 0:
            conn.execute("COMMIT")
            return "DUPLICATE ignored (already analyzed)"
        student, session, t, etype = conn.execute(
            "SELECT student_id, session_id, occurred_at, event_type FROM events WHERE event_id = ?",
            (event_id,)).fetchone()
        result = "analyzed, no flag"
        if etype == "full_solution_request":
            times = [r[0] for r in conn.execute(
                "SELECT occurred_at FROM events WHERE student_id = ? AND session_id = ? "
                "AND event_type = 'full_solution_request' AND occurred_at BETWEEN ? AND ?",
                (student, session, t - config.WINDOW_SECONDS, t + config.WINDOW_SECONDS))]
            if r1_met(times):
                cur = conn.execute("INSERT OR IGNORE INTO flags VALUES (?, ?, 'R1', ?, ?, ?)",
                                   (student, session, event_id, config.REASON, store.now()))
                result = f"analyzed, FLAGGED {student}" if cur.rowcount else f"analyzed, {student} already flagged"
        conn.execute("COMMIT")
        return result
    except Exception:
        conn.execute("ROLLBACK")
        raise


def main():
    store.init_db()
    conn = store.connect()
    n = store.redeliver_unacked(conn)
    store.log("worker", f"STARTED (messages returned to the queue after a restart: {n})")
    while True:
        msg = store.take(conn)
        if not msg:
            time.sleep(0.2)
            continue
        msg_id, event_id = msg
        if conn.execute("DELETE FROM test_drops WHERE event_id = ?", (event_id,)).rowcount:
            store.ack(conn, msg_id)
            store.log("worker", f"LOST {event_id} (demo: message acknowledged without processing)")
            continue
        try:
            outcome = process(conn, event_id)
        except Exception as e:
            store.ack(conn, msg_id)     # left for the reconciler, which re-sends at most 5 times
            store.log("worker", f"REJECTED {event_id}: {e}")
            continue
        store.ack(conn, msg_id)
        store.log("worker", f"ACK {event_id}: {outcome}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:   # Ctrl+C: stop quietly
        pass
