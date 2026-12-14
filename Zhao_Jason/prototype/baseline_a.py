"""Baseline A (Section 3): ONE application does intake, analysis, and the dashboard.

Same tables, same POST /events code (intake.accept_event), same analysis code (worker.process),
same dashboard pages. The only design difference from B is where analysis runs:
    B: a separate worker process fed by RabbitMQ
    A: a background thread inside this process, fed by an in-memory queue, plus a rescan every
       RESCAN_INTERVAL_S that picks up any saved event with no processed_events row
       (this rescan plays the reconciler's role, so A can also recover lost work)

Run:  uvicorn baseline_a:app --port 8000
Settings: RESCAN_INTERVAL_S (default 10), ANALYSIS_CPU_MS (see common.py),
          CRASH_AFTER_COMMIT (event ID; the process exits after committing it, as in the worker)
"""

import os
import queue
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from psycopg_pool import ConnectionPool

import common as c
import dashboard
import intake
import worker

log = c.get_logger("baseline_a")
RESCAN_INTERVAL = float(os.environ.get("RESCAN_INTERVAL_S", "10"))
CRASH_AFTER_COMMIT = os.environ.get("CRASH_AFTER_COMMIT", "")
todo: "queue.Queue[str]" = queue.Queue()
stop = threading.Event()


def analysis_loop() -> None:
    conn = c.db_connect()
    while not stop.is_set():
        try:
            event_id = todo.get(timeout=0.5)
        except queue.Empty:
            continue
        try:
            outcome = worker.process(conn, event_id)
        except Exception as e:  # leave it for the rescan
            log.info("ERROR %s: %s", event_id, e)
            if conn.broken:
                conn = c.db_connect()
            continue
        if event_id == CRASH_AFTER_COMMIT and outcome.startswith("processed"):
            log.info("CRASH after commit: %s (the whole application exits)", event_id)
            os._exit(137)
        log.info("ANALYZED %s %s", event_id, outcome)


def rescan_loop() -> None:
    while not stop.wait(RESCAN_INTERVAL):
        try:
            with intake.pool.connection() as conn:
                rows = conn.execute("SELECT e.event_id FROM events e LEFT JOIN processed_events p USING (event_id) "
                                    "WHERE p.event_id IS NULL ORDER BY e.event_id").fetchall()
            for (eid,) in rows:
                todo.put(eid)
            if rows:
                log.info("RESCAN queued %d unanalyzed events", len(rows))
        except Exception as e:
            log.info("RESCAN ERROR %s", e)


@asynccontextmanager
async def lifespan(_app):
    intake.pool = ConnectionPool(c.DATABASE_URL, min_size=2, max_size=12, open=True, timeout=intake.POOL_TIMEOUT)
    for target in (analysis_loop, rescan_loop):
        threading.Thread(target=target, daemon=True).start()
    log.info("STARTED single application: rescan every %ss", RESCAN_INTERVAL)
    yield
    stop.set()
    intake.pool.close()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok", "design": "A"}


@app.post("/events")
async def post_events(request: Request):
    response = await intake.post_events(request)          # identical validation and storage code
    if response.status_code == 202:                       # handed to in-process analysis, not a queue
        todo.put(intake.json.loads(response.body)["event_id"])
    return response


app.add_api_route("/api/summary", dashboard.summary, methods=["GET"])
app.add_api_route("/dashboard", dashboard.dashboard, methods=["GET"], response_class=dashboard.HTMLResponse)
