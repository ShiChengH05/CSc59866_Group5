"""Tiny replicated log used only for the Assignment 2 evidence experiment.
ROLE=primary: accepts PUT /put, pushes entries in order to replicas, retrying.
ROLE=replica: applies entries in order; exits at boot if primary is unreachable
(models a naive replica that syncs once at startup)."""
import os, sys, json, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
ROLE = os.environ["ROLE"]
PRIMARY = os.environ.get("PRIMARY", "primary")
REPLICAS = [r for r in os.environ.get("REPLICAS", "").split(",") if r]
log, lock, applied = [], threading.Lock(), 0

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def reply(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        self.reply(200, {"applied": len(log) if ROLE == "primary" else applied})
    def do_POST(self):
        global applied
        n = int(self.headers.get("Content-Length", 0)); body = json.loads(self.rfile.read(n) or b"{}")
        if ROLE == "primary":
            with lock: log.append(body.get("v")); seq = len(log)
            self.reply(200, {"seq": seq})
        else:
            with lock:
                if body["seq"] == applied + 1: applied += 1
                self.reply(200, {"applied": applied})

def pusher(host):
    known = 0
    while True:
        try:
            with lock: n = len(log)
            while known < n:
                req = urllib.request.Request(f"http://{host}:8080/", data=json.dumps({"seq": known + 1}).encode(), method="POST")
                r = json.load(urllib.request.urlopen(req, timeout=0.5)); known = r["applied"]
                with lock: n = len(log)
        except Exception:
            pass
        time.sleep(0.1)

if ROLE == "replica":
    try: urllib.request.urlopen(f"http://{PRIMARY}:8080/", timeout=1)
    except Exception: print("primary unreachable at boot; exiting", flush=True); sys.exit(1)
else:
    for r in REPLICAS: threading.Thread(target=pusher, args=(r,), daemon=True).start()
ThreadingHTTPServer(("0.0.0.0", 8080), H).serve_forever()
