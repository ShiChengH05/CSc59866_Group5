"""Tiny replicated log used as the lab service (lab content, not part of the runner).
ROLE=primary: accepts POST /put, pushes entries in order to replicas, retrying; keeps its log on its data
              volume (DATA_DIR, default /data), so old data survives a restart unless the volume is removed.
ROLE=replica: applies entries in order; exits at boot if the primary is unreachable
              (models a naive replica that syncs once at startup).
GET / returns {"applied": n}. PORT defaults to 8080."""
import os, sys, json, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "8080"))
log, lock, applied, logf = [], threading.Lock(), 0, None
ROLE = os.environ.get("ROLE", "primary")


def next_applied(applied, seq):
    """Replica rule (protects C1): accept entry `seq` only if it is the next one. A duplicate or a gap changes nothing."""
    return applied + 1 if seq == applied + 1 else applied


def load_log(path):
    """Read the primary's saved log (one JSON value per line); a missing file is an empty log."""
    if not os.path.exists(path):
        return []
    return [json.loads(l) for l in open(path) if l.strip()]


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
            with lock:
                log.append(body.get("v")); seq = len(log)
                if logf: logf.write(json.dumps(body.get("v")) + "\n"); logf.flush()
            self.reply(200, {"seq": seq})
        else:
            with lock:
                applied = next_applied(applied, body["seq"])
                self.reply(200, {"applied": applied})


def pusher(host):
    known = 0
    while True:
        try:
            with lock: n = len(log)
            while known < n:
                req = urllib.request.Request(f"http://{host}:{PORT}/", data=json.dumps({"seq": known + 1}).encode(), method="POST")
                r = json.load(urllib.request.urlopen(req, timeout=0.5)); known = r["applied"]
                with lock: n = len(log)
        except Exception:
            pass
        time.sleep(0.1)


def main():
    global log, logf
    primary = os.environ.get("PRIMARY", "primary")
    replicas = [r for r in os.environ.get("REPLICAS", "").split(",") if r]
    data_dir = os.environ.get("DATA_DIR", "/data")
    if ROLE == "primary" and os.path.isdir(data_dir):
        path = os.path.join(data_dir, "log.jsonl")
        log = load_log(path)
        logf = open(path, "a")
    if ROLE == "replica":
        try: urllib.request.urlopen(f"http://{primary}:{PORT}/", timeout=1)
        except Exception: print("primary unreachable at boot; exiting", flush=True); sys.exit(1)
    else:
        for r in replicas: threading.Thread(target=pusher, args=(r,), daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()


if __name__ == "__main__":
    main()
