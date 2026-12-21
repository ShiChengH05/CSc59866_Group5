"""Assignment 3 feasibility check: can Compose + docker network disconnect give
(a) readiness-ordered start, (b) a cut that isolates only the target, restored on time,
(c) cleanup that removes containers, network and volumes?  Usage: python3 feasibility.py [trials]"""
import subprocess as sp, time, json, os, sys, csv
HERE = os.path.dirname(os.path.abspath(__file__)); os.chdir(HERE)
NET = "kvfeas_default"
def sh(*a): return sp.run(a, capture_output=True, text=True)
def reach(frm, to):  # can container `frm` reach service `to` on port 8080?
    return sh("docker", "exec", f"kvfeas-{frm}-1", "wget", "-qO-", "-T", "1", f"http://{to}:8080/").returncode == 0
def started(c): return sh("docker", "inspect", "-f", "{{.State.StartedAt}}", f"kvfeas-{c}-1").stdout.strip()
def leftovers():
    names = sh("docker", "ps", "-a", "--filter", "label=com.docker.compose.project=kvfeas", "-q").stdout.split()
    nets = sh("docker", "network", "ls", "--filter", "name=kvfeas", "-q").stdout.split()
    vols = sh("docker", "volume", "ls", "--filter", "name=kvfeas", "-q").stdout.split()
    return len(names), len(nets), len(vols)
rows = []
for i in range(1, int(sys.argv[1]) + 1 if len(sys.argv) > 1 else 6):
    sh("docker", "compose", "down", "-v")
    t = time.time(); up = sh("docker", "compose", "up", "-d", "--wait"); t_ready = time.time() - t
    order_ok = started("primary") < started("replica1") and started("primary") < started("replica2")
    alive = all(sh("docker", "inspect", "-f", "{{.State.Running}}", f"kvfeas-{c}-1").stdout.strip() == "true" for c in ("primary", "replica1", "replica2"))
    sh("docker", "exec", "kvfeas-primary-1", "sh", "-c", "echo run%d > /data/marker" % i)
    before = (reach("replica1", "primary"), reach("replica2", "primary"))
    t0 = time.time(); sh("docker", "network", "disconnect", NET, "kvfeas-replica1-1"); t_cut = time.time() - t0
    during = (reach("replica1", "primary"), reach("replica2", "primary"))
    time.sleep(5)
    t1 = time.time(); sh("docker", "network", "connect", NET, "kvfeas-replica1-1"); t_conn = time.time() - t1
    dl = time.time() + 10; back = None
    while time.time() < dl:
        if reach("replica1", "primary"): back = time.time() - t1; break
        time.sleep(0.1)
    sh("docker", "compose", "down")                      # without -v: does old data survive?
    sh("docker", "compose", "up", "-d", "--wait")
    survives = sh("docker", "exec", "kvfeas-primary-1", "cat", "/data/marker").stdout.strip() == "run%d" % i
    sh("docker", "compose", "down", "-v"); left = leftovers()
    rows.append(dict(trial=i, ready_s=round(t_ready, 1), replicas_started_after_primary=order_ok, all_running=alive,
        reach_before=before, reach_during_cut=during, disconnect_call_s=round(t_cut, 2), connect_call_s=round(t_conn, 2),
        reachable_again_after_s=None if back is None else round(back, 2), volume_survives_plain_down=survives,
        leftovers_after_down_v=left))
    print(rows[-1], flush=True)
with open("results.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
