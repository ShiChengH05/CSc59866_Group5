"""Intake program: POST /events, plus the outbox publisher and the reconciler (Sections 5 and 7).

    python intake.py                 (normally started by run_demo.py)

ACCEPT_EVENT: validate -> save the event AND its outbox row in ONE transaction -> reply.
    202 new event accepted | 200 identical retry, returns the saved outcome | 409 same ID,
    different content | 400 invalid | 401 wrong token | 413 body over 4 KB | 503 store unavailable
PUBLISH_OUTBOX (every 1 s): send every saved-but-unsent event to the queue.
RECONCILE (every 10 s): re-send any event with no analysis record whose last send was over 30 s
    ago; after 5 re-sends mark it `stuck` (shown on the dashboard).
"""
import json
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import config
import store

REQUIRED = ["event_id", "student_id", "session_id", "occurred_at", "event_type", "text"]
lock = threading.Lock()   # one writer at a time inside this program


def validate(ev):
    if not isinstance(ev, dict):
        return "invalid_json", None
    for k in REQUIRED:
        if k not in ev or not isinstance(ev[k], str) or ev[k] == "":
            return "missing_field", k
    if ev["event_type"] not in config.EVENT_TYPES:
        return "invalid_value", "event_type"
    if len(ev["text"]) > config.MAX_TEXT_CHARS:
        return "too_long", "text"
    for k in ["event_id", "student_id", "session_id"]:
        if len(ev[k]) > 64:
            return "too_long", k
    try:
        t = store.parse_time(ev["occurred_at"])
    except ValueError:
        return "invalid_value", "occurred_at"
    if t > store.now() + config.FUTURE_LIMIT_SECONDS:
        return "future_timestamp", "occurred_at"
    return None, None


def accept_event(conn, ev):
    h = store.content_hash(ev)
    with lock:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT content_hash FROM events WHERE event_id = ?", (ev["event_id"],)).fetchone()
            if row is None:
                now = store.now()
                conn.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)",
                             (ev["event_id"], ev["student_id"], ev["session_id"], store.parse_time(ev["occurred_at"]),
                              ev["event_type"], ev["text"], h, now))
                conn.execute("INSERT INTO outbox (event_id) VALUES (?)", (ev["event_id"],))
                conn.execute("COMMIT")
                store.log("intake", f"ACCEPTED {ev['event_id']} (saved event + outbox row in one transaction)")
                return 202, {"status": "accepted", "event_id": ev["event_id"], "tutor_reply": config.TUTOR_REPLY}
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    if row[0] == h:
        store.log("intake", f"REPEAT {ev['event_id']} (already saved; nothing new stored)")
        return 200, {"status": "already_accepted", "event_id": ev["event_id"], "tutor_reply": config.TUTOR_REPLY}
    store.log("intake", f"CONFLICT {ev['event_id']} (same ID, different content; original kept)")
    return 409, {"error": "conflict", "event_id": ev["event_id"]}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):          # keep the console readable
        pass

    def reply(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            return self.reply(200, {"status": "ok"})
        self.reply(404, {"error": "not_found"})

    def do_POST(self):
        if self.path != "/events":
            return self.reply(404, {"error": "not_found"})
        if self.headers.get("X-Sender-Token") != config.SENDER_TOKEN:
            return self.reply(401, {"error": "unauthorized"})
        length = int(self.headers.get("Content-Length") or 0)
        if length > config.MAX_BODY_BYTES:
            return self.reply(413, {"error": "too_large"})
        try:
            ev = json.loads(self.rfile.read(length) or b"null")
        except ValueError:
            return self.reply(400, {"error": "invalid_json"})
        err, field = validate(ev)
        if err:
            return self.reply(400, {"error": err, "field": field})
        try:
            code, body = accept_event(self.server.conn, ev)
        except sqlite3.Error as e:
            store.log("intake", f"STORE ERROR {e}")
            return self.reply(503, {"error": "store_unavailable"})
        self.reply(code, body)


def publisher_loop(conn):
    while True:
        time.sleep(config.PUBLISH_INTERVAL_S)
        with lock:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute("SELECT event_id FROM outbox WHERE published_at IS NULL ORDER BY event_id").fetchall()
            now = store.now()
            for (eid,) in rows:
                store.publish(conn, eid)
                conn.execute("UPDATE outbox SET published_at = ?, last_sent_at = ? WHERE event_id = ?", (now, now, eid))
            conn.execute("COMMIT")
        for (eid,) in rows:
            store.log("intake", f"PUBLISHED {eid} to the queue")


def reconciler_loop(conn):
    while True:
        time.sleep(config.SWEEP_INTERVAL_S)
        with lock:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                "SELECT o.event_id, o.resend_count FROM outbox o LEFT JOIN processed_events p USING (event_id) "
                "WHERE p.event_id IS NULL AND o.published_at IS NOT NULL AND o.stuck = 0 AND o.last_sent_at < ? "
                "ORDER BY o.event_id", (store.now() - config.SWEEP_THRESHOLD_S,)).fetchall()
            now = store.now()
            for eid, n in rows:
                store.publish(conn, eid)
                conn.execute("UPDATE outbox SET last_sent_at = ?, resend_count = ?, stuck = ? WHERE event_id = ?",
                             (now, n + 1, 1 if n + 1 >= config.RESEND_LIMIT else 0, eid))
            conn.execute("COMMIT")
        for eid, n in rows:
            store.log("intake", f"RECONCILER found {eid} saved but not analyzed -> RESENT (resend_count={n + 1})")


def main():
    store.init_db()
    server = ThreadingHTTPServer(("127.0.0.1", config.INTAKE_PORT), Handler)
    server.conn = store.connect()
    for loop in (publisher_loop, reconciler_loop):
        threading.Thread(target=loop, args=(store.connect(),), daemon=True).start()
    store.log("intake", f"STARTED on http://127.0.0.1:{config.INTAKE_PORT} "
                        f"(publisher every {config.PUBLISH_INTERVAL_S:g} s; reconciler every "
                        f"{config.SWEEP_INTERVAL_S:g} s, threshold {config.SWEEP_THRESHOLD_S:g} s)")
    server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:   # Ctrl+C: stop quietly
        pass
