"""T7 benchmark (Q3): design B (separate services) versus baseline A (one application).

Same tables, same intake code, same analysis code; only where analysis runs differs.
Workload: fixture F-G, 100 events per run, sent by 10 concurrent senders on a fixed schedule of
20 events per second (so requests keep arriving while analysis runs), 3 runs per cell.

Conditions:
    normal          analysis as built
    heavy_analysis  every analyzed event also does ANALYSIS_CPU_MS=50 ms of CPU work
                    (a stand-in for a heavier analyzer; it is simulated, not a real LLM)
    analysis_crash  the analysis step exits right after committing G050 (B: the worker process;
                    A: the whole application, because analysis lives inside it). Each request is
                    sent once, with no retry, so failures are counted. Afterward the crashed part
                    is restarted and the time until every accepted event is analyzed is measured.

Writes evidence/t7_requests.csv and evidence/t7_summary.json.   Run:  python bench_t7.py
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

import common as c
import fixtures as fx
import stack

RUNS = int(os.environ.get("RUNS", "3"))
RATE = float(os.environ.get("RATE_PER_S", "20"))
OUT = pathlib.Path(os.environ.get("EVIDENCE_DIR", pathlib.Path(__file__).resolve().parent.parent / "evidence"))
CONDITIONS = {"normal": {}, "heavy_analysis": {"ANALYSIS_CPU_MS": "50"},
              "analysis_crash": {"CRASH_AFTER_COMMIT": "G050"}}


def pct(values, p):
    v = sorted(values)
    return v[max(0, min(len(v) - 1, int(round(p / 100 * len(v) + 0.5)) - 1))]


def start(s, design, env):
    if design == "B":
        s.intake_env, s.worker_env = dict(env), dict(env)
        s.start_intake()
        s.start_worker()
    else:
        s._start("app", [stack.sys.executable, "-m", "uvicorn", "baseline_a:app", "--port", str(stack.INTAKE_PORT),
                         "--log-level", "warning"], env)
        stack.wait_http(f"{stack.INTAKE}/health")


def one_run(design, cond, run):
    stack.reset_state()
    s = stack.Stack(f"t7_{design}_{cond}_{run}")
    env = {**CONDITIONS[cond], "SWEEP_INTERVAL_S": "10", "SWEEP_THRESHOLD_S": "30", "RESCAN_INTERVAL_S": "10"}
    start(s, design, env)
    t0 = time.perf_counter() + 0.2

    def timed(item):
        i, ev = item
        time.sleep(max(0, t0 + i / RATE - time.perf_counter()))
        t = time.perf_counter()
        try:
            code = stack.send(ev).status_code
        except Exception:
            code = "no_response"
        return ev["event_id"], code, (time.perf_counter() - t) * 1000

    try:
        with ThreadPoolExecutor(10) as pool:
            rows = list(pool.map(timed, enumerate(fx.F_G)))
        accepted = [r[0] for r in rows if r[1] == 202]
        res = {"design": design, "condition": cond, "run": run, "requests": rows}
        if cond == "analysis_crash":
            key = "worker" if design == "B" else "app"
            stack.wait_until(lambda: s.exited(key), timeout=10)
            s.procs.pop(key, None)
            t = time.time()
            start(s, design, {k: v for k, v in env.items() if k != "CRASH_AFTER_COMMIT"}) if design == "A" \
                else s.start_worker(extra_env={"CRASH_AFTER_COMMIT": ""})
            ok = stack.wait_until(lambda: stack.db_counts()["processed_events"] >= len(accepted), timeout=60, step=0.2)
            res["recovery_after_restart_s"] = round(time.time() - t, 2) if ok else None
        else:
            stack.wait_until(lambda: stack.db_counts()["processed_events"] >= len(accepted), timeout=60, step=0.2)
        with c.db_connect(autocommit=True) as conn:
            res["accept_to_analyzed_s"] = [float(x) for (x,) in conn.execute(
                "SELECT extract(epoch FROM p.processed_at - e.received_at) FROM events e "
                "JOIN processed_events p USING (event_id)").fetchall()]
            res["accepted_not_analyzed"] = conn.execute(
                "SELECT count(*) FROM events e LEFT JOIN processed_events p USING (event_id) "
                "WHERE p.event_id IS NULL").fetchone()[0]
        res["counts"] = stack.db_counts()
        res["accepted"] = len(accepted)
    finally:
        s.stop_all()
    return res


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    results = [one_run(d, cond, r) for cond in CONDITIONS for d in ["B", "A"] for r in range(1, RUNS + 1)]
    with open(OUT / "t7_requests.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["design", "condition", "run", "event_id", "http_status", "response_ms"])
        for res in results:
            for eid, code, ms in res["requests"]:
                w.writerow([res["design"], res["condition"], res["run"], eid, code, f"{ms:.2f}"])
    with c.db_connect(autocommit=True) as conn:
        pg = conn.execute("SHOW server_version").fetchone()[0]
    summary = {"recorded_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "workload": f"F-G, 100 events per run, 10 concurrent senders, {RATE:g} events/s, {RUNS} runs per cell",
               "environment": {"python": platform.python_version(), "postgresql": pg, "os": platform.platform(),
                               "cpus": os.cpu_count(), "note": "all processes on one machine"},
               "cells": {}}
    for cond in CONDITIONS:
        for d in ["B", "A"]:
            rs = [r for r in results if r["design"] == d and r["condition"] == cond]
            ok_ms = [x[2] for r in rs for x in r["requests"] if x[1] == 202]
            bad = [x for r in rs for x in r["requests"] if x[1] != 202]
            delays = [v for r in rs for v in r["accept_to_analyzed_s"]]
            cell = {"requests": sum(len(r["requests"]) for r in rs), "unsuccessful": len(bad),
                    "unsuccessful_per_run": [sum(1 for x in r["requests"] if x[1] != 202) for r in rs],
                    "response_ms_successful": {"median": round(statistics.median(ok_ms), 1),
                                               "p95": round(pct(ok_ms, 95), 1), "max": round(max(ok_ms), 1)},
                    "per_run_p95_ms": [round(pct([x[2] for x in r["requests"] if x[1] == 202], 95), 1) for r in rs],
                    "accept_to_analyzed_s": {"median": round(statistics.median(delays), 2),
                                             "p95": round(pct(delays, 95), 2), "max": round(max(delays), 2)},
                    "accepted_per_run": [r["accepted"] for r in rs],
                    "accepted_not_analyzed_at_end": [r["accepted_not_analyzed"] for r in rs],
                    "max_rows_per_event": max(r["counts"]["max_rows_per_event"] for r in rs)}
            if cond == "analysis_crash":
                cell["recovery_after_restart_s"] = [r["recovery_after_restart_s"] for r in rs]
            summary["cells"][f"{d}_{cond}"] = cell
    (OUT / "t7_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
