"""Read-only instructor dashboard.

Run:  uvicorn dashboard:app --port 8080
Open: http://127.0.0.1:8080/dashboard?token=instructor-token
JSON: http://127.0.0.1:8080/api/summary?token=instructor-token
"""

import html

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

import common as c

app = FastAPI()


def authorized(request: Request) -> bool:
    token = request.headers.get("X-Instructor-Token") or request.query_params.get("token")
    return token == c.INSTRUCTOR_TOKEN


def load():
    with c.db_connect(autocommit=True) as conn:
        events = conn.execute(
            "SELECT e.event_id, e.student_id, e.event_type, e.occurred_at AT TIME ZONE 'UTC', "
            "CASE WHEN p.event_id IS NOT NULL THEN 'analyzed' WHEN o.stuck THEN 'stuck' ELSE 'pending analysis' END, "
            "o.resend_count FROM events e JOIN outbox o USING (event_id) "
            "LEFT JOIN processed_events p USING (event_id) ORDER BY e.occurred_at, e.event_id").fetchall()
        flags = conn.execute("SELECT student_id, session_id, trigger_event_id, reason, created_at "
                             "FROM flags ORDER BY student_id").fetchall()
    return events, flags


@app.get("/api/summary")
def summary(request: Request):
    if not authorized(request):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    events, flags = load()
    status = {}
    for e in events:
        status[e[4]] = status.get(e[4], 0) + 1
    return {"events": len(events), "status": status, "flags": len(flags),
            "flagged_students": [f[0] for f in flags],
            "event_status": {e[0]: e[4] for e in events}}


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    if not authorized(request):
        return HTMLResponse("<h1>401 Unauthorized</h1>", status_code=401)
    events, flags = load()
    esc = html.escape
    flag_rows = "".join(f"<tr><td>{esc(f[0])}</td><td>{esc(f[2])}</td><td>{esc(f[3])}</td></tr>" for f in flags)
    ev_rows = "".join(f"<tr><td>{esc(e[0])}</td><td>{esc(e[1])}</td><td>{esc(e[2])}</td>"
                      f"<td>{e[3]:%Y-%m-%d %H:%M:%S}</td><td>{esc(e[4])}</td><td>{e[5]}</td></tr>" for e in events)
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Review dashboard</title>
<style>body{{font-family:sans-serif;margin:2em}}table{{border-collapse:collapse;margin-bottom:2em}}
td,th{{border:1px solid #ccc;padding:4px 8px}}th{{background:#eee}}</style></head><body>
<h1>Review dashboard</h1>
<h2>Review flags ({len(flags)})</h2>
<table><tr><th>Student</th><th>Triggered by</th><th>Reason</th></tr>{flag_rows}</table>
<h2>Events ({len(events)})</h2>
<table><tr><th>Event</th><th>Student</th><th>Type</th><th>Occurred (UTC)</th><th>Status</th><th>Re-sends</th></tr>{ev_rows}</table>
</body></html>"""
