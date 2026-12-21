"""Instructor dashboard (read only): http://127.0.0.1:8080/?token=instructor-token

Shows every saved event with its status (pending analysis, analyzed, stuck), how many times the
reconciler re-sent it, and the R1 review flags. The page refreshes itself every 2 seconds.
JSON summary: /api/summary?token=instructor-token
"""
import html
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import config
import store


def summary(conn):
    rows = conn.execute(
        "SELECT e.event_id, e.student_id, e.occurred_at, e.event_type, o.resend_count, o.stuck, "
        "p.event_id IS NOT NULL FROM events e JOIN outbox o USING (event_id) "
        "LEFT JOIN processed_events p USING (event_id) ORDER BY e.event_id").fetchall()
    events = [{"event_id": r[0], "student_id": r[1], "occurred_utc": store.iso(r[2]), "event_type": r[3],
               "resends": r[4], "status": "analyzed" if r[6] else ("stuck" if r[5] else "pending analysis")}
              for r in rows]
    flags = [{"student_id": r[0], "trigger_event_id": r[1], "reason": r[2]} for r in conn.execute(
        "SELECT student_id, trigger_event_id, reason FROM flags ORDER BY student_id")]
    counts = {s: sum(1 for e in events if e["status"] == s) for s in ["analyzed", "pending analysis", "stuck"]}
    return {"events_saved": len(events), "counts": counts, "flags": flags, "events": events}


PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="refresh" content="2">
<title>Instructor dashboard</title><style>
body{{font-family:Segoe UI,Arial,sans-serif;margin:24px;font-size:18px;color:#1a1a1a}}
h1{{font-size:26px;margin:0 0 4px}} h2{{font-size:21px;margin:22px 0 8px}}
.note{{color:#555;font-size:15px}} .cards{{display:flex;gap:14px;margin:14px 0}}
.card{{border:1px solid #ccc;border-radius:8px;padding:10px 18px;min-width:120px}}
.card b{{display:block;font-size:30px}}
table{{border-collapse:collapse;min-width:720px}} th,td{{border:1px solid #ccc;padding:6px 12px;text-align:left}}
th{{background:#f2f2f2}} .pending{{font-weight:bold}} .stuck{{font-weight:bold;text-decoration:underline}}
</style></head><body>
<h1>Instructor dashboard</h1>
<div class="note">Fictional demo data. Refreshes every 2 seconds. A flag is a suggestion to review, never a finding.</div>
<div class="cards">
<div class="card">Saved<b>{saved}</b></div><div class="card">Analyzed<b>{analyzed}</b></div>
<div class="card">Pending analysis<b>{pending}</b></div><div class="card">Stuck<b>{stuck}</b></div>
<div class="card">Review flags<b>{nflags}</b></div></div>
<h2>Review flags</h2>{flags}
<h2>Events</h2>
<table><tr><th>Event</th><th>Student</th><th>Occurred (UTC)</th><th>Type</th><th>Status</th><th>Re-sends</th></tr>
{rows}</table></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, ctype, data):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        if parse_qs(url.query).get("token", [""])[0] != config.INSTRUCTOR_TOKEN:
            return self.send(401, "text/plain", b"401: add ?token=instructor-token to the address")
        conn = store.connect()             # one connection per request
        try:
            s = summary(conn)
        finally:
            conn.close()
        if url.path == "/api/summary":
            return self.send(200, "application/json", json.dumps(s, indent=2).encode())
        rows = "\n".join(
            f"<tr><td>{html.escape(e['event_id'])}</td><td>{html.escape(e['student_id'])}</td><td>{e['occurred_utc']}</td>"
            f"<td>{e['event_type']}</td><td class=\"{e['status'].split()[0]}\">{e['status']}</td><td>{e['resends']}</td></tr>"
            for e in s["events"]) or "<tr><td colspan=6>No events yet</td></tr>"
        flags = ("<table><tr><th>Student</th><th>Triggered by</th><th>Reason</th></tr>" + "".join(
            f"<tr><td>{html.escape(f['student_id'])}</td><td>{html.escape(f['trigger_event_id'])}</td>"
            f"<td>{html.escape(f['reason'])}</td></tr>" for f in s["flags"]) + "</table>") if s["flags"] else "<p>No flags yet.</p>"
        page = PAGE.format(saved=s["events_saved"], analyzed=s["counts"]["analyzed"], pending=s["counts"]["pending analysis"],
                           stuck=s["counts"]["stuck"], nflags=len(s["flags"]), flags=flags, rows=rows)
        self.send(200, "text/html; charset=utf-8", page.encode())


def main():
    store.init_db()
    server = ThreadingHTTPServer(("127.0.0.1", config.DASHBOARD_PORT), Handler)
    store.log("dashboard", f"STARTED on http://127.0.0.1:{config.DASHBOARD_PORT}/?token={config.INSTRUCTOR_TOKEN}")
    server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:   # Ctrl+C: stop quietly
        pass
