"""Intake program: POST /events (ACCEPT_EVENT), outbox publisher, and reconciler.

Run:  uvicorn intake:app --port 8000
Settings (environment variables):
    RECONCILER_ENABLED   "1" (default) or "0" for the queue-only baseline
    SWEEP_INTERVAL_S     seconds between sweeps (default 10)
    SWEEP_THRESHOLD_S    re-send events last sent more than this many seconds ago (default 30)
    PUBLISH_INTERVAL_S   seconds between outbox publisher passes (default 1)
    POOL_TIMEOUT_S       seconds a request waits for a database connection before 503 (default 5)
"""

import json
import os
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg_pool import ConnectionPool
from starlette.concurrency import run_in_threadpool

import common as c

log = c.get_logger("intake")
RECONCILER_ENABLED = os.environ.get("RECONCILER_ENABLED", "1") == "1"
SWEEP_INTERVAL = float(os.environ.get("SWEEP_INTERVAL_S", "10"))
SWEEP_THRESHOLD = float(os.environ.get("SWEEP_THRESHOLD_S", "30"))
PUBLISH_INTERVAL = float(os.environ.get("PUBLISH_INTERVAL_S", "1"))
POOL_TIMEOUT = float(os.environ.get("POOL_TIMEOUT_S", "5"))

pool: ConnectionPool | None = None
stop = threading.Event()


def reject(status: int, error: str, field: str | None = None) -> JSONResponse:
    body = {"status": "rejected", "error": error}
    if field:
        body["field"] = field
    return JSONResponse(body, status_code=status)


def validate(ev) -> tuple[str, str | None] | None:
    """Return (error, field) for the first problem, or None if the event is valid."""
    if not isinstance(ev, dict):
        return "invalid_body", None
    limits = {"event_id": 64, "student_id": 32, "session_id": 32, "text": 2000}
    for f in ["event_id", "student_id", "session_id", "occurred_at", "event_type", "text"]:
        if f not in ev:
            return "missing_field", f
        if not isinstance(ev[f], str) or ev[f] == "":
            return "invalid_value", f
    for f, n in limits.items():
        if len(ev[f]) > n:
            return "too_long", f
    if ev["event_type"] not in c.EVENT_TYPES:
        return "invalid_value", "event_type"
    try:
        c.parse_time(ev["occurred_at"])
    except ValueError:
        return "invalid_value", "occurred_at"
    return None


def accept_event(ev: dict) -> JSONResponse:
    """ACCEPT_EVENT from Section 7: event + outbox row in one transaction."""
    occurred = c.parse_time(ev["occurred_at"])
    if occurred > datetime.now(timezone.utc) + timedelta(seconds=c.FUTURE_LIMIT_SECONDS):
        return reject(400, "future_timestamp", "occurred_at")
    h = c.content_hash(ev, occurred)
    ok = {"event_id": ev["event_id"], "status": "accepted", "tutor_reply": c.TUTOR_REPLY}
    try:
        with pool.connection() as conn, conn.transaction():
            cur = conn.execute(
                "INSERT INTO events(event_id, student_id, session_id, occurred_at, event_type, text, content_hash) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (event_id) DO NOTHING",
                (ev["event_id"], ev["student_id"], ev["session_id"], occurred, ev["event_type"], ev["text"], h))
            if cur.rowcount == 1:
                conn.execute("INSERT INTO outbox(event_id) VALUES (%s)", (ev["event_id"],))
                log.info("ACCEPTED %s", ev["event_id"])
                return JSONResponse(ok, status_code=202)
            (existing,) = conn.execute("SELECT content_hash FROM events WHERE event_id = %s",
                                       (ev["event_id"],)).fetchone()
        if existing == h:
            log.info("REPEAT %s -> 200 saved outcome", ev["event_id"])
            return JSONResponse(ok, status_code=200)
        log.info("CONFLICT %s -> 409", ev["event_id"])
        return reject(409, "id_reused_with_different_content")
    except psycopg.Error as e:
        log.info("STORE ERROR %s: %s", ev.get("event_id"), e)
        return reject(503, "store_unavailable")


def publisher_loop() -> None:
    """PUBLISH_OUTBOX: send unpublished outbox rows, then record published_at."""
    conn_mq = ch = None
    while not stop.is_set():
        try:
            if ch is None:
                conn_mq, ch = c.amqp_channel()
            with pool.connection() as conn, conn.transaction():
                rows = conn.execute("SELECT event_id FROM outbox WHERE published_at IS NULL "
                                    "ORDER BY event_id FOR UPDATE SKIP LOCKED LIMIT 100").fetchall()
                for (eid,) in rows:
                    c.publish(ch, eid)
                    conn.execute("UPDATE outbox SET published_at = now(), last_sent_at = now() "
                                 "WHERE event_id = %s", (eid,))
                    log.info("PUBLISHED %s", eid)
        except Exception as e:  # broker or database down: retry on the next pass
            log.info("PUBLISHER ERROR %s", e)
            conn_mq = ch = None
        stop.wait(PUBLISH_INTERVAL)


def reconciler_loop() -> None:
    """RECONCILE: re-send accepted events that were never analyzed."""
    conn_mq = ch = None
    while not stop.wait(SWEEP_INTERVAL):
        try:
            if ch is None:
                conn_mq, ch = c.amqp_channel()
            with pool.connection() as conn, conn.transaction():
                rows = conn.execute(
                    "SELECT o.event_id FROM outbox o LEFT JOIN processed_events p ON p.event_id = o.event_id "
                    "WHERE p.event_id IS NULL AND NOT o.stuck AND o.last_sent_at < now() - make_interval(secs => %s) "
                    "ORDER BY o.event_id FOR UPDATE OF o SKIP LOCKED LIMIT 500", (SWEEP_THRESHOLD,)).fetchall()
                for (eid,) in rows:
                    c.publish(ch, eid)
                    (n,) = conn.execute(
                        "UPDATE outbox SET last_sent_at = now(), resend_count = resend_count + 1, "
                        "stuck = (resend_count + 1 >= %s) WHERE event_id = %s RETURNING resend_count",
                        (c.RESEND_LIMIT, eid)).fetchone()
                    log.info("RESENT %s (resend_count=%s)", eid, n)
        except Exception as e:
            log.info("RECONCILER ERROR %s", e)
            conn_mq = ch = None


@asynccontextmanager
async def lifespan(_app):
    global pool
    pool = ConnectionPool(c.DATABASE_URL, min_size=2, max_size=12, open=True, timeout=POOL_TIMEOUT)
    threads = [threading.Thread(target=publisher_loop, daemon=True)]
    if RECONCILER_ENABLED:
        threads.append(threading.Thread(target=reconciler_loop, daemon=True))
    for t in threads:
        t.start()
    log.info("STARTED reconciler=%s interval=%ss threshold=%ss", RECONCILER_ENABLED, SWEEP_INTERVAL, SWEEP_THRESHOLD)
    yield
    stop.set()
    pool.close()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok", "reconciler": RECONCILER_ENABLED}


@app.post("/events")
async def post_events(request: Request):
    if request.headers.get("X-Sender-Token") != c.SENDER_TOKEN:
        return reject(401, "unauthorized")
    raw = await request.body()
    if len(raw) > c.MAX_BODY_BYTES:
        return reject(413, "body_too_large")
    try:
        ev = json.loads(raw)
    except ValueError:
        return reject(400, "invalid_json")
    problem = validate(ev)
    if problem:
        return reject(400, problem[0], problem[1])
    # Database work runs in a thread so concurrent requests do not block each other.
    return await run_in_threadpool(accept_event, ev)
