"""Shared settings and helpers for the intake, worker, and dashboard programs."""

import hashlib
import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone

import pika
import psycopg

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:5432/postgres")
RABBITMQ_URL = os.environ.get("RABBITMQ_URL", "amqp://guest:guest@127.0.0.1:5672/%2F")
QUEUE = os.environ.get("QUEUE_NAME", "events.to_analyze")
SENDER_TOKEN = os.environ.get("SENDER_TOKEN", "test-token")
INSTRUCTOR_TOKEN = os.environ.get("INSTRUCTOR_TOKEN", "instructor-token")

EVENT_TYPES = {"question", "full_solution_request"}
WINDOW_SECONDS = 600
THRESHOLD = 3
MAX_BODY_BYTES = 4096
FUTURE_LIMIT_SECONDS = 300
RESEND_LIMIT = 5
# Benchmark-only: extra CPU work per analyzed event (ms), standing in for a heavier analyzer.
# Default 0. Used identically by the worker (design B) and baseline A, so both do the same work.
ANALYSIS_CPU_MS = float(os.environ.get("ANALYSIS_CPU_MS", "0"))
TUTOR_REPLY = "Try tracing the loop by hand first."
REASON = ("Review suggested. This is not a finding of misconduct. "
          "Rule R1: 3 or more full-solution requests within 600 seconds.")


def get_logger(name: str) -> logging.Logger:
    logging.basicConfig(stream=sys.stdout, level=logging.INFO,
                        format="%(asctime)s.%(msecs)03d %(name)s %(message)s",
                        datefmt="%Y-%m-%dT%H:%M:%S")
    return logging.getLogger(name)


def db_connect(autocommit: bool = False) -> psycopg.Connection:
    return psycopg.connect(DATABASE_URL, autocommit=autocommit)


def amqp_channel():
    """Open a connection and channel with publisher confirms and a durable queue."""
    conn = pika.BlockingConnection(pika.URLParameters(RABBITMQ_URL))
    ch = conn.channel()
    ch.queue_declare(queue=QUEUE, durable=True)
    ch.confirm_delivery()
    return conn, ch


def publish(ch, event_id: str) -> None:
    """Publish one persistent message; raises if the broker does not confirm."""
    ch.basic_publish(exchange="", routing_key=QUEUE, body=json.dumps({"event_id": event_id}),
                     properties=pika.BasicProperties(delivery_mode=2), mandatory=True)


def parse_time(value: str) -> datetime:
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("timestamp must include a UTC offset")
    return t.astimezone(timezone.utc).replace(microsecond=0)


def content_hash(ev: dict, occurred: datetime) -> str:
    canonical = {"event_id": ev["event_id"], "student_id": ev["student_id"],
                 "session_id": ev["session_id"], "occurred_at": occurred.strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "event_type": ev["event_type"], "text": ev["text"]}
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def simulated_analysis_cost() -> None:
    """Busy-wait ANALYSIS_CPU_MS of pure-Python CPU work (holds the interpreter lock, like real analysis)."""
    if ANALYSIS_CPU_MS <= 0:
        return
    import time
    end = time.perf_counter() + ANALYSIS_CPU_MS / 1000
    x = 0
    while time.perf_counter() < end:
        x += 1


def r1_flag(times: list[datetime]) -> bool:
    """Rule R1: some 3 full-solution requests whose times span at most 600 s (inclusive)."""
    ts = sorted(times)
    return any((ts[i + 2] - ts[i]) <= timedelta(seconds=WINDOW_SECONDS) for i in range(len(ts) - 2))
