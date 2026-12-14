"""T8 (invalid input, access, database down) and T9 (flag wording and dashboard access), over HTTP."""

import json
import pathlib
import subprocess
import sys

from datetime import datetime, timedelta, timezone

import requests

import common as c
import fixtures as fx
import stack

GOOD = fx.event("G003", "G-S1", fx.BASE + fx.timedelta(minutes=8))


def post(body, token=c.SENDER_TOKEN, raw=None, url=None):
    data = raw if raw is not None else json.dumps(body)
    return requests.post(f"{url or stack.INTAKE}/events", data=data,
                         headers={"X-Sender-Token": token}, timeout=15)


def test_t8_invalid_input_and_access(record):
    s = stack.Stack("t8_input").start_all()
    try:
        cases = {
            "missing event_id": post({k: v for k, v in GOOD.items() if k != "event_id"}),
            "bad event_type": post({**GOOD, "event_type": "give_me_code"}),
            "text 2,001 characters": post({**GOOD, "text": "x" * 2001}),
            "occurred_at 10 minutes ahead": post({**GOOD, "occurred_at": (datetime.now(timezone.utc) + timedelta(
                minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")}),
            "5 KB body": post(None, raw=json.dumps({**GOOD, "pad": "x" * 5000})),
            "wrong token": post(GOOD, token="wrong"),
            "not JSON": post(None, raw="{not json"),
        }
        counts_after_bad = stack.db_counts()
        # Database unreachable: a second intake instance pointed at a port with no database.
        env = {**stack.os.environ, "DATABASE_URL": "postgresql://postgres:postgres@127.0.0.1:5999/postgres",
               "POOL_TIMEOUT_S": "2", "RECONCILER_ENABLED": "0", "PYTHONUNBUFFERED": "1"}
        log = open(pathlib.Path(stack.LOG_DIR) / "t8_input_intake_nodb.log", "a")
        p = subprocess.Popen([sys.executable, "-m", "uvicorn", "intake:app", "--port", "8009", "--log-level",
                              "warning"], cwd=stack.HERE, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            stack.wait_http("http://127.0.0.1:8009/health")
            cases["valid event, database unreachable"] = post(GOOD, url="http://127.0.0.1:8009")
        finally:
            p.terminate()
            p.wait(10)
        counts_final = stack.db_counts()
    finally:
        s.stop_all()
    expected = {"missing event_id": 400, "bad event_type": 400, "text 2,001 characters": 400,
                "occurred_at 10 minutes ahead": 400, "5 KB body": 413, "wrong token": 401, "not JSON": 400,
                "valid event, database unreachable": 503}
    observed = {k: {"status": r.status_code, "body": r.json()} for k, r in cases.items()}
    record("T8_invalid_input_and_access", {
        "setup": "Send each invalid request to a running intake. For the database case, a second intake "
                 "instance is started with DATABASE_URL pointing at a port where no database listens.",
        "expected": {"status": expected, "rows_stored": 0}, "observed": observed,
        "rows_stored": {k: counts_final[k] for k in ["events", "outbox"]}})
    assert {k: v["status"] for k, v in observed.items()} == expected
    assert counts_after_bad["events"] == 0 and counts_final["events"] == 0 and counts_final["outbox"] == 0


def test_t9_flag_wording_and_dashboard_access(record):
    s = stack.Stack("t9_access").start_all()
    try:
        for e in fx.F_A:
            stack.send(e)
        stack.wait_until(lambda: stack.db_counts()["flags"] == 1, timeout=10)
        with c.db_connect(autocommit=True) as conn:
            reasons = [r[0] for r in conn.execute("SELECT reason FROM flags").fetchall()]
        no_token = {"dashboard": requests.get(f"{stack.DASHBOARD}/dashboard", timeout=10).status_code,
                    "api_summary": requests.get(f"{stack.DASHBOARD}/api/summary", timeout=10).status_code,
                    "wrong_token": requests.get(f"{stack.DASHBOARD}/dashboard?token=wrong", timeout=10).status_code}
        with_token = requests.get(f"{stack.DASHBOARD}/dashboard", headers=stack.INSTRUCTOR, timeout=10).status_code
    finally:
        s.stop_all()
    # C1: no page, field, or log label may say a student cheated or is struggling.
    words = ["cheat", "struggl", "misconduct_found", "dishonest"]
    sources = ["dashboard.py", "schema.sql", "worker.py", "intake.py", "common.py"]
    hits = {f: [w for w in words if w in (stack.HERE / f).read_text().lower()] for f in sources}
    sentence = "Review suggested. This is not a finding of misconduct."
    record("T9_flag_wording_and_access", {
        "setup": "Run F-A, read every flags.reason, request the dashboard without, with a wrong, and with "
                 "the instructor token, and search the program sources for judgment labels.",
        "expected": {"every_reason_has_sentence": True, "no_token": 401, "with_token": 200, "label_hits": {}},
        "observed": {"reasons": reasons, "every_reason_has_sentence": all(sentence in r for r in reasons),
                     "no_or_wrong_token": no_token, "with_token": with_token,
                     "label_hits": {k: v for k, v in hits.items() if v}}})
    assert reasons and all(sentence in r for r in reasons)
    assert set(no_token.values()) == {401} and with_token == 200
    assert not any(hits.values())
