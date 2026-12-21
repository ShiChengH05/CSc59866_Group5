"""Saved state: one SQLite file shared by the three programs.

DESIGN.md uses PostgreSQL and RabbitMQ. This demo keeps the same four tables and keys but stores
them in SQLite, and stands in for RabbitMQ with a small `queue` table that has the same delivery
rules: a message is handed to one worker at a time, removed only when the worker acknowledges it,
and handed out again if the worker stops before acknowledging. That keeps the demo runnable on any
computer with Python alone.
"""
import json
import hashlib
import sqlite3
import time
from datetime import datetime, timezone

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (            -- every accepted request, saved once
    event_id     TEXT PRIMARY KEY,
    student_id   TEXT NOT NULL,
    session_id   TEXT NOT NULL,
    occurred_at  REAL NOT NULL,                -- seconds since 1970, UTC
    event_type   TEXT NOT NULL,
    text         TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    received_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS outbox (            -- delivery state for each saved event
    event_id     TEXT PRIMARY KEY REFERENCES events(event_id),
    published_at REAL,
    last_sent_at REAL,
    resend_count INTEGER NOT NULL DEFAULT 0,
    stuck        INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS processed_events (  -- one row per analyzed event: the duplicate guard
    event_id     TEXT PRIMARY KEY REFERENCES events(event_id),
    processed_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS flags (             -- at most one R1 flag per student and session
    student_id       TEXT NOT NULL,
    session_id       TEXT NOT NULL,
    rule_id          TEXT NOT NULL,
    trigger_event_id TEXT NOT NULL REFERENCES events(event_id),
    reason           TEXT NOT NULL,
    created_at       REAL NOT NULL,
    UNIQUE (student_id, session_id, rule_id)
);
CREATE TABLE IF NOT EXISTS queue (             -- stand-in for the RabbitMQ queue events.to_analyze
    msg_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id     TEXT NOT NULL,
    delivered    INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS test_drops (        -- demo only: messages to lose on purpose
    event_id     TEXT PRIMARY KEY
);
CREATE INDEX IF NOT EXISTS events_student_time ON events (student_id, session_id, event_type, occurred_at);
"""


def connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, timeout=15, isolation_level=None,  # explicit transactions
                           check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=15000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(reset: bool = False) -> None:
    if reset and config.DB_PATH.exists():
        for suffix in ("", "-wal", "-shm"):
            p = config.DB_PATH.with_name(config.DB_PATH.name + suffix)
            if p.exists():
                p.unlink()
    conn = connect()
    conn.executescript(SCHEMA)
    conn.close()


def now() -> float:
    return time.time()


def parse_time(text: str) -> float:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def content_hash(ev: dict) -> str:
    keys = ["event_id", "student_id", "session_id", "occurred_at", "event_type", "text"]
    return hashlib.sha256(json.dumps({k: ev[k] for k in keys}, sort_keys=True).encode()).hexdigest()


# ---- the queue (broker stand-in) ----

def publish(conn: sqlite3.Connection, event_id: str) -> None:
    conn.execute("INSERT INTO queue (event_id) VALUES (?)", (event_id,))


def take(conn: sqlite3.Connection):
    """Hand the oldest waiting message to this worker (like a broker delivery)."""
    conn.execute("BEGIN IMMEDIATE")
    row = conn.execute("SELECT msg_id, event_id FROM queue WHERE delivered = 0 ORDER BY msg_id LIMIT 1").fetchone()
    if row:
        conn.execute("UPDATE queue SET delivered = 1 WHERE msg_id = ?", (row[0],))
    conn.execute("COMMIT")
    return row


def ack(conn: sqlite3.Connection, msg_id: int) -> None:
    conn.execute("DELETE FROM queue WHERE msg_id = ?", (msg_id,))


def redeliver_unacked(conn: sqlite3.Connection) -> int:
    """On worker start: messages handed out but never acknowledged become waiting again,
    as RabbitMQ does when a consumer disconnects."""
    return conn.execute("UPDATE queue SET delivered = 0 WHERE delivered = 1").rowcount


def log(program: str, message: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {message}", flush=True)
