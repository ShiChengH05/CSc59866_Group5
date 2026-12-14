"""Smoke test of the Docker Compose deployment (run by CI; needs Docker).

Checks, against the five containers started by `docker compose up -d --build --wait`:
  1. Normal path (T1 in containers): F-A -> 3 analyzed, 1 flag for S1.
  2. Worker container stopped (T4 in containers): a new event stays `pending analysis`; after
     `docker compose start worker` it is analyzed.
  3. Saved state survives `docker compose down` + `up` (volumes pgdata and mqdata kept).
Writes compose_smoke.json to EVIDENCE_DIR.   Run from Zhao_Jason/:  python prototype/compose_smoke.py
"""

import json
import os
import pathlib
import subprocess
import time
from datetime import datetime, timezone

import requests

import fixtures as fx

INTAKE, DASH = "http://127.0.0.1:8000", "http://127.0.0.1:8080"
SENDER, INSTR = {"X-Sender-Token": "test-token"}, {"X-Instructor-Token": "instructor-token"}
OUT = pathlib.Path(os.environ.get("EVIDENCE_DIR", "."))
COMPOSE = ["docker", "compose", "-f", str(pathlib.Path(__file__).resolve().parent.parent / "compose.yaml")]


def dc(*args):
    r = subprocess.run(COMPOSE + list(args), capture_output=True, text=True, timeout=300)
    return r.returncode


def summary():
    return requests.get(f"{DASH}/api/summary", headers=INSTR, timeout=10).json()


def wait(pred, timeout):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if pred():
                return True
        except requests.RequestException:
            pass
        time.sleep(0.5)
    return False


def send(ev):
    return requests.post(f"{INTAKE}/events", data=json.dumps(ev), headers=SENDER, timeout=10).status_code


def main():
    out = {"recorded_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "code_revision": os.environ.get("GITHUB_SHA", "local")[:12]}
    out["1_normal"] = {"responses": [send(e) for e in fx.F_A]}
    ok1 = wait(lambda: summary()["status"].get("analyzed") == 3 and summary()["flags"] == 1, 30)
    out["1_normal"].update(summary_short(), passed=ok1)

    out["2_worker_stopped"] = {"stop_rc": dc("stop", "worker")}
    late = fx.event("G003", "G-S1", fx.BASE)
    out["2_worker_stopped"]["response"] = send(late)
    time.sleep(4)
    pending = summary()["event_status"].get("G003")
    out["2_worker_stopped"]["status_while_stopped"] = pending
    out["2_worker_stopped"]["start_rc"] = dc("start", "worker")
    t = time.time()
    ok2 = wait(lambda: summary()["event_status"].get("G003") == "analyzed", 60)
    out["2_worker_stopped"].update(seconds_after_start=round(time.time() - t, 1),
                                   passed=ok2 and pending == "pending analysis")

    before = summary_short()
    out["3_restart"] = {"down_rc": dc("down"), "up_rc": dc("up", "-d", "--wait")}
    ok3 = wait(lambda: summary()["events"] == before["events"], 60)
    after = summary_short()
    out["3_restart"].update(before=before, after=after, passed=ok3 and after == before)

    out["passed"] = all(out[k]["passed"] for k in ["1_normal", "2_worker_stopped", "3_restart"])
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "compose_smoke.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))
    raise SystemExit(0 if out["passed"] else 1)


def summary_short():
    s = summary()
    return {"events": s["events"], "status": s["status"], "flags": s["flags"], "flagged_students": s["flagged_students"]}


if __name__ == "__main__":
    main()
