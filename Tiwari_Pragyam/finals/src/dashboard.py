#!/usr/bin/env python3
"""Live demo dashboard for the lab runner (stdlib only, plus PyYAML which the runner already needs).

    python3 dashboard.py            # serves http://127.0.0.1:8765 and opens it in your browser

The page shows the lab file (editable), starts a real run of runner/runner.py when you press Run,
shows the runner's own log lines as they happen, the applied count of each node (read once per second),
and finally compares expected with observed values from the results file.
Nothing is simulated: every number on the page comes from the runner or from Docker.
"""
import glob, json, os, re, shutil, subprocess, sys, tempfile, threading, time, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
LABDIR = os.path.join(HERE, "labs", "replicated-kv")
LAB = os.path.join(LABDIR, "lab.yaml")
DEMO_LAB = os.path.join(LABDIR, "lab.demo.yaml")
RUNNER = os.path.join(HERE, "runner", "runner.py")
PROJECT = "lab-replicated-kv"
PORT = int(os.environ.get("DASH_PORT", "8765"))
LINE = re.compile(r"^\[\s*([0-9.]+)s\]\s*(.*)$")

S = {"running": False, "started": None, "lines": [], "counts": {}, "exit": None, "results": None, "params": None,
     "stderr": "", "id": 0}
LOCK = threading.Lock()


def reset():
    S.update(running=False, started=None, lines=[], counts={}, exit=None, results=None, stderr="")


def poll_counts(run_id):
    """Once per second: applied count of every lab container (primary over its published port, others via docker exec)."""
    while True:
        with LOCK:
            if S["id"] != run_id or not S["running"]:
                return
        counts = {}
        try:
            out = subprocess.run(["docker", "ps", "--filter", f"label=com.docker.compose.project={PROJECT}", "--format",
                                  '{{.ID}} {{.Label "com.docker.compose.service"}}'], capture_output=True, text=True, timeout=5).stdout
            for row in out.splitlines():
                cid, svc = row.split()
                if svc == "primary":
                    try:
                        counts[svc] = json.load(urllib.request.urlopen("http://127.0.0.1:18080/", timeout=1))["applied"]
                    except Exception:
                        pass
                else:
                    r = subprocess.run(["docker", "exec", cid, "wget", "-qO-", "-T", "1", "http://127.0.0.1:8080/"],
                                       capture_output=True, text=True, timeout=5)
                    try:
                        counts[svc] = json.loads(r.stdout)["applied"]
                    except Exception:
                        pass
        except Exception:
            pass
        with LOCK:
            if S["id"] == run_id:
                for k, v in counts.items():
                    S["counts"][k] = v
        time.sleep(1)


def do_run(text, run_id):
    results_dir = tempfile.mkdtemp(prefix="dash-results-")
    try:
        with open(DEMO_LAB, "w") as fh:
            fh.write(text)
        proc = subprocess.Popen([sys.executable, "-u", RUNNER, "run", DEMO_LAB, "--results-dir", results_dir],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=HERE)
        threading.Thread(target=poll_counts, args=(run_id,), daemon=True).start()
        err = []
        threading.Thread(target=lambda: err.append(proc.stderr.read()), daemon=True).start()
        for line in proc.stdout:
            m = LINE.match(line.strip())
            if m:
                with LOCK:
                    S["lines"].append({"t": float(m.group(1)), "msg": m.group(2)})
        code = proc.wait()
        time.sleep(0.2)
        res = None
        files = glob.glob(os.path.join(results_dir, "*.json"))
        if files:
            res = json.load(open(files[0]))
        with LOCK:
            S.update(exit=code, results=res, stderr=(err[0] if err else "")[-600:], running=False)
    finally:
        shutil.rmtree(results_dir, ignore_errors=True)
        try:
            os.remove(DEMO_LAB)
        except FileNotFoundError:
            pass


def params_of(text):
    try:
        d = yaml.safe_load(text)
        f, w = d["failure"], d["workload"]
        return {"start": f["start_after_seconds"], "duration": f["duration_seconds"], "target": f["target"],
                "rate": w.get("writes_per_second", 5), "total": w.get("total_seconds", 30)}
    except Exception:
        return None


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self.send(200, open(os.path.join(HERE, "dashboard.html"), "rb").read(), "text/html; charset=utf-8")
        elif self.path == "/api/lab":
            self.send(200, json.dumps({"yaml": open(LAB).read()}))
        elif self.path == "/api/state":
            with LOCK:
                out = dict(S, elapsed=(time.monotonic() - S["started"]) if S["started"] else 0)
            self.send(200, json.dumps(out))
        else:
            self.send(404, "{}")

    def do_POST(self):
        if self.path != "/api/run":
            return self.send(404, "{}")
        text = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)) or 2) or b"{}").get("yaml", "")
        with LOCK:
            if S["running"]:
                return self.send(409, json.dumps({"error": "a run is already in progress"}))
            reset()
            S["id"] += 1
            S.update(running=True, started=time.monotonic(), params=params_of(text))
            rid = S["id"]
        threading.Thread(target=do_run, args=(text, rid), daemon=True).start()
        self.send(200, json.dumps({"ok": True}))


def main():
    if subprocess.run(["docker", "info"], capture_output=True).returncode != 0:
        print("Docker is not running. Start Docker Desktop and try again.")
        sys.exit(4)
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    url = f"http://127.0.0.1:{PORT}"
    print(f"Lab runner dashboard: {url}   (Ctrl-C to stop)")
    if "--no-open" not in sys.argv:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
