"""Corrected in Assignment 4: catch-up is timed while the writer is still running (the original joined the
writer thread first, so catch-up included the wait for writes to stop). Two definitions are now recorded.
Original doc: Run the 3-node lab repeatedly with varied start mode and cut timing; write results.csv.
Usage: python3 run_trials.py   (needs Docker). Cut mechanism: docker network disconnect/connect."""
import subprocess as sp, time, json, random, threading, urllib.request, csv, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
IMG, NET = "python:3.12-alpine", "kvlab"
def sh(*a, check=False): return sp.run(a, capture_output=True, text=True, check=check)
def applied(c):
    r = sh("docker", "exec", c, "wget", "-qO-", "-T", "1", "http://127.0.0.1:8080/")
    try: return json.loads(r.stdout)["applied"]
    except Exception: return None
def start(name, role, extra=()):
    ports = ["-p", "18080:8080"] if name == "primary" else []
    sh("docker", "run", "-d", "--name", name, "--network", NET, *ports, "-e", f"ROLE={role}", *extra,
       "-v", f"{HERE}/node.py:/node.py:ro", IMG, "python", "/node.py")
def cleanup():
    sh("docker", "rm", "-f", "primary", "replica1", "replica2"); sh("docker", "network", "rm", NET)
def trial(mode, cut_at, jitter, idx):
    cleanup(); sh("docker", "network", "create", NET)
    rep = ["-e", "REPLICAS=replica1,replica2"]
    if mode == "ready":   # primary first, wait until it answers
        start("primary", "primary", rep)
        while applied("primary") is None: time.sleep(0.2)
        start("replica1", "replica"); start("replica2", "replica")
    else:                 # replicas first, no readiness wait (naive compose)
        start("replica1", "replica"); start("replica2", "replica"); time.sleep(0.3)
        start("primary", "primary", rep)
    time.sleep(2.0)
    alive = {c: sh("docker", "inspect", "-f", "{{.State.Running}}", c).stdout.strip() == "true" for c in ("replica1", "replica2")}
    t0 = time.time(); acks = []; stop = False
    def writer():
        i = 0
        while time.time() - t0 < 20:
            try:
                req = urllib.request.Request("http://localhost:18080/put", data=json.dumps({"v": i}).encode(), method="POST")
                json.load(urllib.request.urlopen(req, timeout=2)); acks.append(time.time() - t0)
            except Exception: pass
            i += 1; time.sleep(0.2)
    w = threading.Thread(target=writer); w.start()
    time.sleep(max(0, cut_at + jitter - (time.time() - t0)))
    tc = time.time(); sh("docker", "network", "disconnect", NET, "replica1")
    time.sleep(10)
    p_seq = applied("primary"); r1 = applied("replica1") if alive["replica1"] else None
    missing = None if r1 is None else p_seq - r1
    trc = time.time(); sh("docker", "network", "connect", NET, "replica1"); cut_len = trc - tc
    catch_value = None; catch_equal = None
    deadline = time.time() + 30
    while alive["replica1"] and time.time() < deadline and (catch_value is None or catch_equal is None):
        a1 = applied("replica1"); ap = applied("primary")
        if a1 is not None and ap is not None:
            if catch_value is None and a1 >= p_seq: catch_value = time.time() - trc
            if catch_equal is None and a1 == ap: catch_equal = time.time() - trc
        time.sleep(0.1)
    w.join()
    during = sum(1 for a in acks if tc - t0 <= a <= trc - t0)
    time.sleep(1)
    seqs = [applied(c) for c in ("primary", "replica1", "replica2")]
    agree = len(set(seqs)) == 1 and None not in seqs
    row = dict(trial=idx, mode=mode, cut_at_s=round(cut_at + jitter, 1), cut_len_s=round(cut_len, 1),
               replica1_alive=alive["replica1"], replica2_alive=alive["replica2"], writes_total=len(acks),
               writes_during_cut=during, missing_on_replica1_at_cut_end=missing,
               catch_up_to_value_at_reconnect_s=None if catch_value is None else round(catch_value, 1), catch_up_to_current_primary_s=None if catch_equal is None else round(catch_equal, 1), final_agreement=agree, final_applied=seqs)
    cleanup(); return row
plan = []
for i in range(4): plan.append(("ready", 4, 0))                                   # controlled: same timing
for i in range(4): plan.append(("ready", 4, random.Random(i).uniform(0, 5)))      # cut typed at a varying moment
for i in range(4): plan.append(("naive", 4, 0))                                   # replicas start before primary
rows = []
for i, (m, c, j) in enumerate(plan, 1):
    r = trial(m, c, j, i); rows.append(r); print(r, flush=True)
with open(os.path.join(HERE, "results.csv"), "w", newline="") as f:
    wr = csv.DictWriter(f, fieldnames=list(rows[0])); wr.writeheader(); wr.writerows(rows)
