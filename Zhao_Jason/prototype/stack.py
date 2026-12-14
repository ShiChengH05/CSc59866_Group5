"""Start, reset, and stop the three programs (intake, worker, dashboard) for tests and benchmarks.

Assumes PostgreSQL and RabbitMQ are already running (see README.md).
"""

import json
import os
import pathlib
import signal
import subprocess
import sys
import time

import pika
import requests

import common as c

HERE = pathlib.Path(__file__).resolve().parent
INTAKE_PORT = int(os.environ.get("INTAKE_PORT", "8000"))
DASHBOARD_PORT = int(os.environ.get("DASHBOARD_PORT", "8080"))
INTAKE = f"http://127.0.0.1:{INTAKE_PORT}"
DASHBOARD = f"http://127.0.0.1:{DASHBOARD_PORT}"
LOG_DIR = pathlib.Path(os.environ.get("LOG_DIR", HERE / "logs"))
SENDER = {"X-Sender-Token": c.SENDER_TOKEN}
INSTRUCTOR = {"X-Instructor-Token": c.INSTRUCTOR_TOKEN}


def reset_state() -> None:
    """Recreate all tables (schema.sql) and empty the queue."""
    with c.db_connect(autocommit=True) as conn:
        conn.execute((HERE / "schema.sql").read_text())
    conn_mq = pika.BlockingConnection(pika.URLParameters(c.RABBITMQ_URL))
    ch = conn_mq.channel()
    ch.queue_declare(queue=c.QUEUE, durable=True)
    ch.queue_purge(c.QUEUE)
    conn_mq.close()


class Stack:
    def __init__(self, name: str, intake_env=None, worker_env=None):
        self.name, self.intake_env, self.worker_env = name, intake_env or {}, worker_env or {}
        self.procs = {}
        LOG_DIR.mkdir(parents=True, exist_ok=True)

    def _start(self, key, cmd, extra_env):
        env = {**os.environ, **extra_env, "PYTHONUNBUFFERED": "1"}
        log = open(LOG_DIR / f"{self.name}_{key}.log", "a")
        self.procs[key] = subprocess.Popen(cmd, cwd=HERE, env=env, stdout=log, stderr=subprocess.STDOUT)

    def start_intake(self):
        self._start("intake", [sys.executable, "-m", "uvicorn", "intake:app", "--port", str(INTAKE_PORT),
                               "--log-level", "warning"], self.intake_env)
        wait_http(f"{INTAKE}/health")

    def start_worker(self, key="worker", extra_env=None):
        self._start(key, [sys.executable, "worker.py"], {**self.worker_env, **(extra_env or {})})
        time.sleep(1.5)

    def start_dashboard(self):
        self._start("dashboard", [sys.executable, "-m", "uvicorn", "dashboard:app", "--port",
                                  str(DASHBOARD_PORT), "--log-level", "warning"], {})
        wait_http(f"{DASHBOARD}/api/summary", headers=INSTRUCTOR)

    def start_all(self):
        reset_state()
        self.start_intake()
        self.start_worker()
        self.start_dashboard()
        return self

    def stop(self, key):
        p = self.procs.pop(key, None)
        if p and p.poll() is None:
            p.send_signal(signal.SIGTERM)
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()

    def kill(self, key):
        """Hard stop (SIGKILL): no cleanup, like a crash or power loss."""
        p = self.procs.pop(key, None)
        if p and p.poll() is None:
            p.kill()
            p.wait(10)

    def exited(self, key) -> bool:
        p = self.procs.get(key)
        return p is not None and p.poll() is not None

    def stop_all(self):
        for key in list(self.procs):
            self.stop(key)


def wait_http(url, headers=None, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if requests.get(url, headers=headers, timeout=2).status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(0.3)
    raise RuntimeError(f"{url} did not become ready")


def send(ev) -> requests.Response:
    return requests.post(f"{INTAKE}/events", data=json.dumps(ev), headers=SENDER, timeout=10)


def send_with_retry(ev, tries=5) -> int:
    """The simulator's retry policy (Section 5): on no reply or 503, resend the SAME event_id,
    waiting 1, 2, 4, 8 s. Returns the final HTTP status, or 0 if every try failed."""
    for i in range(tries):
        try:
            r = send(ev)
            if r.status_code != 503:
                return r.status_code
        except requests.RequestException:
            pass
        if i < tries - 1:
            time.sleep(2 ** i)
    return 0


def queue_depth() -> int:
    """Messages waiting in the queue (ready, not delivered to a connected worker)."""
    conn = pika.BlockingConnection(pika.URLParameters(c.RABBITMQ_URL))
    n = conn.channel().queue_declare(queue=c.QUEUE, durable=True, passive=True).method.message_count
    conn.close()
    return n


def summary() -> dict:
    return requests.get(f"{DASHBOARD}/api/summary", headers=INSTRUCTOR, timeout=10).json()


def db_counts() -> dict:
    with c.db_connect(autocommit=True) as conn:
        q = lambda sql: conn.execute(sql).fetchone()[0]
        return {"events": q("SELECT count(*) FROM events"), "outbox": q("SELECT count(*) FROM outbox"),
                "processed_events": q("SELECT count(*) FROM processed_events"),
                "flags": q("SELECT count(*) FROM flags"),
                "resent_total": q("SELECT coalesce(sum(resend_count),0) FROM outbox"),
                "max_rows_per_event": q("SELECT coalesce(max(n),0) FROM (SELECT count(*) n FROM processed_events "
                                        "GROUP BY event_id) x")}


def wait_until(pred, timeout, step=0.5):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(step)
    return pred()
