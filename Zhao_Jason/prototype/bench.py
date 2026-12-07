"""Benchmark for Q3: does intake stay fast when the worker is stopped?

Workload: the 100 events of fixture F-G (unique IDs per run), sent by 10 concurrent senders.
Conditions:
    worker_running  baseline: the normal system
    worker_stopped  analysis down; events wait in the queue (worker started afterward)
Each condition runs RUNS times (default 3) from a fresh database and queue.

Measures every request, including unsuccessful ones:
    response time (ms) of POST /events, HTTP status
    acceptance-to-analyzed delay (s) = processed_at - received_at (worker_running only)
    drain time (s) from the worker being ready until all 100 are analyzed (worker_stopped only)

Writes evidence/benchmark_requests.csv (one row per request) and evidence/benchmark_summary.json.
Run:  python bench.py
"""

import csv
import json
import os
import pathlib
import platform
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import psycopg

import common as c
import fixtures as fx
import stack

RUNS = int(os.environ.get("RUNS", "3"))
SENDERS = int(os.environ.get("SENDERS", "10"))
OUT = pathlib.Path(os.environ.get("EVIDENCE_DIR", pathlib.Path(__file__).resolve().parent.parent / "evidence"))


def pct(values, p):
    v = sorted(values)
    k = max(0, min(len(v) - 1, int(round(p / 100 * len(v) + 0.5)) - 1))
    return v[k]


def timed_send(ev):
    t = time.perf_counter()
    try:
        code = stack.send(ev).status_code
    except Exception:
        code = "error"
    return ev["event_id"], code, (time.perf_counter() - t) * 1000


def one_run(condition, run):
    s = stack.Stack(f"bench_{condition}_{run}")
    stack.reset_state()
    s.start_intake()
    s.start_dashboard()
    if condition == "worker_running":
        s.start_worker()
    try:
        with ThreadPoolExecutor(SENDERS) as pool:
            rows = list(pool.map(timed_send, fx.F_G))
        result = {"condition": condition, "run": run, "requests": rows}
        if condition == "worker_running":
            stack.wait_until(lambda: stack.db_counts()["processed_events"] == 100, timeout=30)
        else:
            s.start_worker()                      # includes a fixed 1.5 s wait for the worker to connect
            t = time.time()
            stack.wait_until(lambda: stack.db_counts()["processed_events"] == 100, timeout=60, step=0.05)
            result["drain_seconds"] = round(time.time() - t, 2)
        with c.db_connect(autocommit=True) as conn:
            result["accept_to_analyzed_s"] = [float(x) for (x,) in conn.execute(
                "SELECT extract(epoch FROM p.processed_at - e.received_at) FROM events e "
                "JOIN processed_events p USING (event_id)").fetchall()]
        result["counts"] = stack.db_counts()
    finally:
        s.stop_all()
    return result


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    results = [one_run(cond, r) for cond in ["worker_running", "worker_stopped"] for r in range(1, RUNS + 1)]
    with open(OUT / "benchmark_requests.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["condition", "run", "event_id", "http_status", "response_ms"])
        for res in results:
            for eid, code, ms in res["requests"]:
                w.writerow([res["condition"], res["run"], eid, code, f"{ms:.2f}"])
    with psycopg.connect(c.DATABASE_URL) as conn:
        pg = conn.execute("SHOW server_version").fetchone()[0]
    summary = {"recorded_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "workload": f"fixture F-G, 100 events per run, {SENDERS} concurrent senders, {RUNS} runs per condition",
               "environment": {"python": platform.python_version(), "postgresql": pg, "os": platform.platform(),
                               "cpus": os.cpu_count(), "note": "all processes on one machine"},
               "conditions": {}}
    for cond in ["worker_running", "worker_stopped"]:
        rs = [r for r in results if r["condition"] == cond]
        ms = [x[2] for r in rs for x in r["requests"]]
        bad = [x for r in rs for x in r["requests"] if x[1] != 202]
        entry = {"requests": len(ms), "unsuccessful": len(bad), "unsuccessful_detail": bad[:10],
                 "response_ms": {"median": round(statistics.median(ms), 1), "p95": round(pct(ms, 95), 1),
                                 "max": round(max(ms), 1)},
                 "per_run_p95_ms": [round(pct([x[2] for x in r["requests"]], 95), 1) for r in rs],
                 "processed_events_per_run": [r["counts"]["processed_events"] for r in rs]}
        delays = [d for r in rs for d in r["accept_to_analyzed_s"]]
        if cond == "worker_running":
            entry["accept_to_analyzed_s"] = {"median": round(statistics.median(delays), 2),
                                             "p95": round(pct(delays, 95), 2), "max": round(max(delays), 2)}
        else:
            entry["drain_seconds_after_worker_ready"] = [r["drain_seconds"] for r in rs]
        summary["conditions"][cond] = entry
    (OUT / "benchmark_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
