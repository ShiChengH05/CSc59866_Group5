"""Integration tests T1 to T7 for the runner (DESIGN.md Section 10). Needs Docker.
Usage: python3 tests/integration.py T1 T3 ...   Raw output goes to evidence/tests/<test>/ ."""
import csv, glob, json, os, shutil, signal, stat, subprocess as sp, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = [sys.executable, os.path.join(ROOT, "runner", "runner.py")]
LAB = os.path.join(ROOT, "labs", "replicated-kv")
OUT = os.environ.get("TEST_OUT") or os.path.join(ROOT, "evidence", "tests")   # CI writes elsewhere so it never overwrites reported evidence
PROJECT = "lab-replicated-kv"
checks = []


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)
    return ok


def objects():
    flt = f"label=com.docker.compose.project={PROJECT}"
    f = lambda *a: len(sp.run(["docker", *a, "--filter", flt], capture_output=True, text=True).stdout.split())
    return {"containers": f("ps", "-a", "-q"), "networks": f("network", "ls", "-q"), "volumes": f("volume", "ls", "-q")}


def make_lab(dirpath, duration=None, start=None, ready=None, compose_edit=None):
    """Copy the lab into a temp folder with changed fields (the lab folder name does not matter)."""
    shutil.copytree(LAB, dirpath)
    for f in (".runner.lock", f".runner-owned-{PROJECT}"):
        p = os.path.join(dirpath, f)
        if os.path.exists(p):
            os.remove(p)
    y = open(os.path.join(dirpath, "lab.yaml")).read()
    if duration is not None: y = y.replace("duration_seconds: 10", f"duration_seconds: {duration}")
    if start is not None: y = y.replace("start_after_seconds: 10", f"start_after_seconds: {start}")
    if ready is not None: y = y.replace("ready_seconds: 60", f"ready_seconds: {ready}")
    open(os.path.join(dirpath, "lab.yaml"), "w").write(y)
    if compose_edit:
        c = open(os.path.join(dirpath, "compose.yaml")).read()
        open(os.path.join(dirpath, "compose.yaml"), "w").write(compose_edit(c))
    return os.path.join(dirpath, "lab.yaml")


def run_runner(lab, results, out_prefix, env=None, timeout=300):
    t = time.time()
    p = sp.run(RUNNER + ["run", lab, "--results-dir", results], capture_output=True, text=True, env=env, timeout=timeout)
    wall = time.time() - t
    open(out_prefix + ".stdout.log", "w").write(p.stdout)
    open(out_prefix + ".stderr.log", "w").write(p.stderr)
    files = sorted(glob.glob(os.path.join(results, "*.json")), key=os.path.getmtime)
    res = json.load(open(files[-1])) if files else None
    return p, res, wall


def start_bg(lab, results):
    return sp.Popen(RUNNER + ["run", lab, "--results-dir", results], stdout=sp.PIPE, stderr=sp.PIPE, text=True, bufsize=1)


def wait_for_line(proc, text, timeout=60):
    lines = []
    t = time.time()
    while time.time() - t < timeout:
        l = proc.stdout.readline()
        if not l:
            break
        lines.append(l)
        if text in l:
            return lines
    return lines


def tolerances_ok(r, scheduled=10, dur=10):
    L = r["cut_end_s"] - r["cut_start_s"]
    return {"status ok and valid": r["status"] == "ok" and r["valid"] is True and r["invalid_reasons"] == [], "cut start within 1 s": abs(r["cut_start_s"] - scheduled) <= 1,
            f"cut length {dur} +-0.5": abs(L - dur) <= 0.5,
            "writes during cut 45-55 (scaled)": 4.5 * dur <= r["writes_during_cut"] <= 5.5 * dur,
            "missing 45-55 (scaled)": 4.5 * dur <= r["missing_on_replica"] <= 5.5 * dur + 1,
            "catch up <= 1 s": r["catch_up_seconds"] is not None and r["catch_up_seconds"] <= 1,
            "agreement": r["final_agreement"] is True,
            "clean start (all counts 0)": all(v == 0 for v in r["initial_applied"].values())}


def T1(n=int(os.environ.get("T1_RUNS", "10"))):
    d = os.path.join(OUT, "T1"); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    rows = []
    skip_short = os.environ.get("T1_SKIP_DURATION") == "1"   # CI skips the duration-5 run
    for i in range(1, n + (1 if skip_short else 2)):
        short = i == n + 1 and not skip_short     # last run: only duration_seconds changed (F5)
        tmp = tempfile.mkdtemp(); lab = make_lab(os.path.join(tmp, "lab"), duration=5 if short else None)
        ev = None
        if i == 1:                               # F1: order of health and start events
            ev = sp.Popen(["docker", "events", "--filter", "type=container", "--format", "{{.Time}} {{.Action}} {{index .Actor.Attributes \"com.docker.compose.service\"}}"],
                          stdout=open(os.path.join(d, "docker_events_run1.log"), "w"), stderr=sp.DEVNULL)
        p, r, wall = run_runner(lab, os.path.join(d, f"results{i}"), os.path.join(d, f"run{i}"))
        if ev:
            time.sleep(1); ev.terminate()
        shutil.rmtree(tmp, ignore_errors=True)
        o = objects()
        ok = r is not None and p.returncode == 0
        tol = tolerances_ok(r, dur=5 if short else 10) if r else {}
        check(f"T1 run {i}{' (duration 5)' if short else ''}: exit 0 and all tolerances", ok and all(tol.values()) and not any(o.values()),
              f"exit={p.returncode} wall={wall:.0f}s leftovers={o} failed={[k for k, v in tol.items() if not v]}")
        rows.append(dict(run=i, variant="duration5" if short else "default", exit=p.returncode, wall_s=round(wall, 1), **{k: (r or {}).get(k) for k in
                    ("status", "cut_start_s", "cut_end_s", "writes_total", "writes_during_cut", "missing_on_replica", "catch_up_seconds",
                     "catch_up_to_current_seconds", "final_agreement")}, leftovers=sum(o.values())))
    with open(os.path.join(d, "summary.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    # F1: the primary became healthy before any replica was started
    ev = [(l.split()[0], l.split(None, 1)[1].rsplit(None, 1)[0], l.split()[-1]) for l in open(os.path.join(d, "docker_events_run1.log")) if len(l.split()) >= 3]
    first = lambda act, svc: next((int(e[0]) for e in ev if e[1].startswith(act) and e[2] == svc), None)
    ph, r1, r2 = first("health_status: healthy", "primary"), first("start", "replica1"), first("start", "replica2")
    check("T1 F1: primary healthy before replica1 and replica2 start", ph and r1 and r2 and ph <= min(r1, r2), f"healthy={ph} starts={r1},{r2}")


def T2():
    d = os.path.join(OUT, "T2"); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    for rep in range(int(os.environ.get("T2_REPEATS", "3"))):        # 4 cut positions x 3 repeats = 12 runs
        for st in (3, 6, 9, 12):
            tmp = tempfile.mkdtemp(); lab = make_lab(os.path.join(tmp, "lab"), start=st)
            p, r, _ = run_runner(lab, os.path.join(d, f"start{st}_{rep + 1}"), os.path.join(d, f"start{st}_{rep + 1}"))
            shutil.rmtree(tmp, ignore_errors=True)
            check(f"T2 cut at {st} s (repeat {rep + 1}): agreement and equal final counts", r and r["final_agreement"] and len(set(r["final_applied"].values())) == 1
                  and r["valid"] is True, f"{r and r['final_applied']}")
    # checker sensitivity: stop replica2 during the workload; the result must report disagreement
    tmp = tempfile.mkdtemp(); lab = make_lab(os.path.join(tmp, "lab"))
    pr = start_bg(lab, os.path.join(d, "sensitivity"))
    wait_for_line(pr, "workload started"); time.sleep(4)
    sp.run(["docker", "stop", f"{PROJECT}-replica2-1"], capture_output=True)
    out, err = pr.communicate(timeout=200)
    open(os.path.join(d, "sensitivity.stdout.log"), "w").write(out)
    files = glob.glob(os.path.join(d, "sensitivity", "*.json")); r = json.load(open(files[0])) if files else None
    shutil.rmtree(tmp, ignore_errors=True)
    check("T2 sensitivity: stopping replica2 is reported as disagreement", r and r["final_agreement"] is False, f"{r and r['final_applied']}")


def T3():
    d = os.path.join(OUT, "T3"); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    # (a) Ctrl-C during the cut, 3 trials; each is followed by a normal run that must be valid
    for i in (1, 2, 3):
        tmp = tempfile.mkdtemp(); lab = make_lab(os.path.join(tmp, "lab")); res = os.path.join(d, f"a{i}_results")
        pr = start_bg(lab, res); lines = wait_for_line(pr, "CUT:"); time.sleep(3); pr.send_signal(signal.SIGINT)
        out, err = pr.communicate(timeout=120)
        open(os.path.join(d, f"a{i}.stdout.log"), "w").write("".join(lines) + out); open(os.path.join(d, f"a{i}.stderr.log"), "w").write(err)
        files = glob.glob(os.path.join(res, "*.json")); r = json.load(open(files[0])) if files else None
        check(f"T3a trial {i}: Ctrl-C during the cut -> exit 130, interrupted, not valid", pr.returncode == 130 and r and r["status"] == "interrupted"
              and r["valid"] is False and r["invalid_reasons"] == ["interrupted"], f"exit={pr.returncode}")
        check(f"T3a trial {i}: nothing left over, no lock", not any(objects().values()) and not os.path.exists(os.path.join(tmp, "lab", ".runner.lock")), str(objects()))
        p, r2, _ = run_runner(lab, res + "_next", os.path.join(d, f"a{i}_next"))
        check(f"T3a trial {i}: the next run is valid", p.returncode == 0 and r2 and r2["valid"] is True, f"exit={p.returncode}")
        shutil.rmtree(tmp, ignore_errors=True)
    # (b) kill -9 during the cut, then run again
    tmp = tempfile.mkdtemp(); lab = make_lab(os.path.join(tmp, "lab")); res = os.path.join(d, "b_results")
    pr = start_bg(lab, res); lines = wait_for_line(pr, "CUT:"); time.sleep(3); pr.kill(); pr.wait()
    time.sleep(1)
    net = sp.run(["docker", "network", "inspect", f"{PROJECT}_default", "-f", "{{range .Containers}}{{.Name}} {{end}}"], capture_output=True, text=True).stdout.split()
    lock = os.path.join(tmp, "lab", ".runner.lock")
    state = {"containers_on_lab_network": sorted(net), "objects": objects(), "lock_exists": os.path.exists(lock),
             "lock": json.load(open(lock)) if os.path.exists(lock) else None, "results_files": glob.glob(os.path.join(res, "*.json"))}
    open(os.path.join(d, "b_state_after_kill.json"), "w").write(json.dumps(state, indent=2))
    pid_dead = state["lock"] and sp.run(["kill", "-0", str(state["lock"]["pid"])], capture_output=True).returncode != 0
    check("T3b: after kill -9: replica1 is off the lab network, containers remain, stale lock, no results file",
          not any("replica1" in n for n in net) and any("replica2" in n for n in net) and state["objects"]["containers"] == 3 and state["lock_exists"] and pid_dead and not state["results_files"], json.dumps(state)[:300])
    p, r, _ = run_runner(lab, res, os.path.join(d, "b_second_run"))
    check("T3b: second run replaces the stale lock and finishes ok", p.returncode == 0 and "stale lock" in open(os.path.join(d, "b_second_run.stdout.log")).read() and r and r["status"] == "ok" and r["final_agreement"], f"exit={p.returncode}")
    check("T3b: second run started empty (initial counts 0)", r and all(v == 0 for v in r["initial_applied"].values()), str(r and r["initial_applied"]))
    check("T3b: nothing left over afterwards, no lock", not any(objects().values()) and not os.path.exists(lock), str(objects()))
    shutil.rmtree(tmp, ignore_errors=True)


def T4():
    d = os.path.join(OUT, "T4"); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    tmp = tempfile.mkdtemp()
    edit = lambda c: c.replace('test: ["CMD", "wget", "-qO-", "-T", "1", "http://127.0.0.1:8080/"], interval: 1s, timeout: 2s, retries: 30}\n  replica2',
                               'test: ["CMD", "false"], interval: 1s, timeout: 2s, retries: 3}\n  replica2', 1)
    lab = make_lab(os.path.join(tmp, "lab"), ready=10, compose_edit=edit)
    p, r, wall = run_runner(lab, os.path.join(d, "results"), os.path.join(d, "run"))
    log = open(os.path.join(d, "run.stdout.log")).read()
    check("T4: exit 3 within about 10-25 s", p.returncode == 3 and wall < 40, f"exit={p.returncode} wall={wall:.0f}s")
    check("T4: status not_ready, measures null, reason names replica1", r and r["status"] == "not_ready" and r["cut_start_s"] is None and any("replica1" in n for n in r["notes"]), str(r and r["notes"]))
    check("T4: no failure injected, nothing left over", "CUT:" not in log and not any(objects().values()), str(objects()))
    shutil.rmtree(tmp, ignore_errors=True)


def T5():
    d = os.path.join(OUT, "T5"); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    shim = os.path.join(d, "shim"); os.makedirs(shim)
    real = shutil.which("docker"); cnt = os.path.join(d, "count")
    open(shim + "/docker", "w").write(f'''#!/bin/sh
if [ "$1" = network ] && [ "$2" = connect ]; then
  n=$(cat {cnt} 2>/dev/null || echo 0)
  if [ "$n" -lt 3 ]; then echo $((n+1)) > {cnt}; echo "simulated failure" >&2; exit 1; fi
fi
exec {real} "$@"
''')
    os.chmod(shim + "/docker", 0o755)
    env = dict(os.environ, PATH=shim + os.pathsep + os.environ["PATH"])
    tmp = tempfile.mkdtemp(); lab = make_lab(os.path.join(tmp, "lab"))
    p, r, _ = run_runner(lab, os.path.join(d, "results"), os.path.join(d, "run"), env=env)
    log = open(os.path.join(d, "run.stdout.log")).read()
    check("T5: exit 5, status fault_error, three failed connect attempts logged", p.returncode == 5 and r and r["status"] == "fault_error" and log.count("connect attempt") == 3, f"exit={p.returncode}")
    check("T5: cleanup ran, nothing left over", not any(objects().values()), str(objects()))
    shutil.rmtree(tmp, ignore_errors=True)


def T6():
    d = os.path.join(OUT, "T6"); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    ro = os.path.join(d, "readonly"); os.makedirs(ro); os.chmod(ro, 0o555)
    tmp = tempfile.mkdtemp(); lab = make_lab(os.path.join(tmp, "lab"))
    p, r, _ = run_runner(lab, ro, os.path.join(d, "run"))
    err = open(os.path.join(d, "run.stderr.log")).read()
    os.chmod(ro, 0o755)
    check("T6: exit 7, JSON printed to stderr, no partial file", p.returncode == 7 and '"final_agreement"' in err and not os.listdir(ro), f"exit={p.returncode} files={os.listdir(ro)}")
    check("T6: cleanup ran, nothing left over", not any(objects().values()), str(objects()))
    shutil.rmtree(tmp, ignore_errors=True)


def T7():
    d = os.path.join(OUT, "T7"); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    cases = {"missing duration_seconds": (lambda y, c: (y.replace("  duration_seconds: 10\n", ""), c)),
             "unknown target": (lambda y, c: (y.replace("target: replica1", "target: replica9"), c)),
             "target is the primary": (lambda y, c: (y.replace("target: replica1", "target: primary"), c)),
             "start+duration+5 > total": (lambda y, c: (y.replace("total_seconds: 30", "total_seconds: 24"), c)),
             "privileged": (lambda y, c: (y, c.replace("  primary:\n", "  primary:\n    privileged: true\n"))),
             "host network": (lambda y, c: (y, c.replace("  primary:\n", "  primary:\n    network_mode: host\n"))),
             "bind mount outside lab": (lambda y, c: (y, c.replace('"./node.py:/node.py:ro", "primary-data', '"/Users:/data:ro", "primary-data'))),
             "bind mount of ..": (lambda y, c: (y, c.replace('"./node.py:/node.py:ro", "primary-data', '"../:/data:ro", "primary-data')))}
    rows = []
    for name, f in cases.items():
        tmp = tempfile.mkdtemp(); lab = os.path.join(tmp, "lab"); shutil.copytree(LAB, lab)
        y, c = f(open(lab + "/lab.yaml").read(), open(lab + "/compose.yaml").read())
        open(lab + "/lab.yaml", "w").write(y); open(lab + "/compose.yaml", "w").write(c)
        before = objects()
        p = sp.run(RUNNER + ["run", lab + "/lab.yaml", "--results-dir", tmp + "/r"], capture_output=True, text=True)
        rows.append((name, p.returncode, p.stderr.strip()))
        check(f"T7 rejected before any container starts: {name}", p.returncode == 2 and objects() == before and "error:" in p.stderr, p.stderr.strip()[:120])
        shutil.rmtree(tmp, ignore_errors=True)
    open(os.path.join(d, "rejections.txt"), "w").write("\n".join(f"{n}: exit {c}: {m}" for n, c, m in rows))
    # M2: a container carrying the project label that this runner did not create
    sp.run(["docker", "run", "-d", "--name", "m2-foreign", "--label", f"com.docker.compose.project={PROJECT}", "python:3.12-alpine", "sleep", "300"], capture_output=True)
    tmp = tempfile.mkdtemp(); lab = make_lab(os.path.join(tmp, "lab"))
    p = sp.run(RUNNER + ["run", lab, "--results-dir", tmp + "/r"], capture_output=True, text=True)
    still = sp.run(["docker", "inspect", "-f", "{{.State.Running}}", "m2-foreign"], capture_output=True, text=True).stdout.strip()
    open(os.path.join(d, "m2.txt"), "w").write(f"exit={p.returncode}\n{p.stderr}\nforeign container still running: {still}\n")
    check("T7 M2: foreign container with the project label -> exit 6, container untouched", p.returncode == 6 and still == "true", f"exit={p.returncode} running={still}")
    sp.run(["docker", "rm", "-f", "m2-foreign"], capture_output=True); shutil.rmtree(tmp, ignore_errors=True)


def T8():
    """Invalid run: the cut is applied 3 s late (test hook). Expected: exit 8, invalid, reason timing_out_of_tolerance."""
    d = os.path.join(OUT, "T8"); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    tmp = tempfile.mkdtemp(); lab = make_lab(os.path.join(tmp, "lab"))
    p = sp.run(RUNNER + ["run", lab, "--results-dir", os.path.join(d, "results"), "--test-cut-delay", "3"], capture_output=True, text=True)
    open(os.path.join(d, "run.stdout.log"), "w").write(p.stdout); open(os.path.join(d, "run.stderr.log"), "w").write(p.stderr)
    r = json.load(open(glob.glob(os.path.join(d, "results", "*.json"))[0]))
    check("T8: exit 8, status invalid, valid false, reason timing_out_of_tolerance only", p.returncode == 8 and r["status"] == "invalid" and r["valid"] is False
          and r["invalid_reasons"] == ["timing_out_of_tolerance"], f"exit={p.returncode} {r['invalid_reasons']}")
    check("T8: cut start is about 13 s (10 s + 3 s), hook recorded, measures still taken", 12.5 <= r["cut_start_s"] <= 13.6 and r["test_hooks"] == ["cut_delay"]
          and r["missing_on_replica"] is not None and r["final_agreement"] is True, f"start={r['cut_start_s']}")
    check("T8: nothing left over", not any(objects().values()), str(objects()))
    shutil.rmtree(tmp, ignore_errors=True)


def T9():
    """Invalid run: the cut is never restored (test hook). Expected: exit 8, reason cut_not_restored, no agreement, no catch-up."""
    d = os.path.join(OUT, "T9"); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    tmp = tempfile.mkdtemp(); lab = make_lab(os.path.join(tmp, "lab"))
    y = open(lab).read().replace("catch_up_seconds: 30", "catch_up_seconds: 5"); open(lab, "w").write(y)
    p = sp.run(RUNNER + ["run", lab, "--results-dir", os.path.join(d, "results"), "--test-skip-restore"], capture_output=True, text=True)
    open(os.path.join(d, "run.stdout.log"), "w").write(p.stdout); open(os.path.join(d, "run.stderr.log"), "w").write(p.stderr)
    r = json.load(open(glob.glob(os.path.join(d, "results", "*.json"))[0]))
    check("T9: exit 8, invalid, reason cut_not_restored", p.returncode == 8 and r["status"] == "invalid" and r["invalid_reasons"] == ["cut_not_restored"], f"exit={p.returncode} {r['invalid_reasons']}")
    check("T9: final_agreement false, catch-up null, cut end null, target behind", r["final_agreement"] is False and r["catch_up_seconds"] is None and r["cut_end_s"] is None
          and r["final_applied"]["replica1"] < r["final_applied"]["primary"], str(r["final_applied"]))
    check("T9: nothing left over (cleanup reconnects and removes)", not any(objects().values()), str(objects()))
    shutil.rmtree(tmp, ignore_errors=True)


def T10():
    """Leftover data: an old volume with an entry exists before the run. (a) the clean start removes it; (b) control: with cleanup.remove_volumes false it does not."""
    d = os.path.join(OUT, "T10"); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    tmp = tempfile.mkdtemp(); lab = make_lab(os.path.join(tmp, "lab"))
    p = sp.run(RUNNER + ["run", lab, "--results-dir", os.path.join(d, "a_results"), "--test-seed-leftover"], capture_output=True, text=True)
    open(os.path.join(d, "a.stdout.log"), "w").write(p.stdout)
    r = json.load(open(glob.glob(os.path.join(d, "a_results", "*.json"))[0]))
    check("T10a: seeded old entry removed: exit 0, valid, initial counts all 0, final counts all 150", p.returncode == 0 and r["valid"] and all(v == 0 for v in r["initial_applied"].values())
          and set(r["final_applied"].values()) == {150} and r["test_hooks"] == ["seed_leftover"], f"{r['initial_applied']} {r['final_applied']}")
    check("T10a: nothing left over", not any(objects().values()), str(objects()))
    shutil.rmtree(tmp, ignore_errors=True)
    tmp = tempfile.mkdtemp(); lab = make_lab(os.path.join(tmp, "lab"))
    y = open(lab).read().replace("remove_volumes: true", "remove_volumes: false"); open(lab, "w").write(y)
    p = sp.run(RUNNER + ["run", lab, "--results-dir", os.path.join(d, "b_results"), "--test-seed-leftover"], capture_output=True, text=True)
    open(os.path.join(d, "b.stdout.log"), "w").write(p.stdout)
    r = json.load(open(glob.glob(os.path.join(d, "b_results", "*.json"))[0]))
    check("T10b control: without volume removal the old entry is seen: exit 8, not_clean_start, primary initial count 1", p.returncode == 8 and r["invalid_reasons"] == ["not_clean_start"]
          and r["initial_applied"]["primary"] == 1, f"{r['initial_applied']}")
    sp.run(["docker", "compose", "-p", PROJECT, "-f", os.path.join(tmp, "lab", "compose.yaml"), "down", "-v", "--remove-orphans"], capture_output=True)
    shutil.rmtree(tmp, ignore_errors=True)


def T11():
    """Docker unavailable: DOCKER_HOST points to a socket that does not exist. Expected: exit 4, nothing created."""
    d = os.path.join(OUT, "T11"); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    tmp = tempfile.mkdtemp(); lab = make_lab(os.path.join(tmp, "lab"))
    before = objects()
    p = sp.run(RUNNER + ["run", lab, "--results-dir", os.path.join(d, "results")], capture_output=True, text=True, env=dict(os.environ, DOCKER_HOST="unix:///nonexistent/docker.sock"))
    open(os.path.join(d, "run.stderr.log"), "w").write(p.stderr)
    check("T11: exit 4, message names docker, no results file, no lock", p.returncode == 4 and "docker" in p.stderr and not glob.glob(os.path.join(d, "results", "*"))
          and not os.path.exists(os.path.join(tmp, "lab", ".runner.lock")), p.stderr.strip()[:100])
    check("T11: nothing created", objects() == before, str(objects()))
    shutil.rmtree(tmp, ignore_errors=True)


def T12():
    """Two runs of one lab at once: the second exits 6 and the first still ends valid."""
    d = os.path.join(OUT, "T12"); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    tmp = tempfile.mkdtemp(); lab = make_lab(os.path.join(tmp, "lab"))
    first = start_bg(lab, os.path.join(d, "first")); wait_for_line(first, "workload started")
    second = sp.run(RUNNER + ["run", lab, "--results-dir", os.path.join(d, "second")], capture_output=True, text=True)
    open(os.path.join(d, "second.stderr.log"), "w").write(second.stderr)
    out, err = first.communicate(timeout=200)
    open(os.path.join(d, "first.stdout.log"), "w").write(out)
    files = glob.glob(os.path.join(d, "first", "*.json")); r = json.load(open(files[0])) if files else None
    check("T12: second run exits 6 naming the lock, writes nothing", second.returncode == 6 and ".runner.lock" in second.stderr and not glob.glob(os.path.join(d, "second", "*")), second.stderr.strip()[:100])
    check("T12: first run still ends ok and valid, nothing left over", first.returncode == 0 and r and r["valid"] is True and not any(objects().values()), f"exit={first.returncode}")
    shutil.rmtree(tmp, ignore_errors=True)


def T13():
    """Why cleanup uses `down -v`: with a plain `down`, written data survives the restart. 3 trials."""
    d = os.path.join(OUT, "T13"); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    tmp = tempfile.mkdtemp(); lab = make_lab(os.path.join(tmp, "lab")); cf = os.path.join(tmp, "lab", "compose.yaml")
    dc = lambda *a: sp.run(["docker", "compose", "-p", PROJECT, "-f", cf, *a], capture_output=True, text=True, cwd=os.path.dirname(cf))
    import urllib.request
    rows = []
    for i in (1, 2, 3):
        dc("down", "-v", "--remove-orphans"); dc("up", "-d", "--wait")
        for v in range(3):
            urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:18080/put", data=json.dumps({"v": v}).encode(), method="POST"), timeout=2).read()
        dc("down"); dc("up", "-d", "--wait")
        cid = dc("ps", "-q", "primary").stdout.split()[0]
        n = json.loads(sp.run(["docker", "exec", cid, "wget", "-qO-", "-T", "1", "http://127.0.0.1:8080/"], capture_output=True, text=True).stdout)["applied"]
        dc("down", "-v", "--remove-orphans"); rows.append(n)
        open(os.path.join(d, "log.txt"), "a").write(f"trial {i}: applied after `down` and `up`: {n}\n")
    check("T13: after plain `down` the 3 written entries are still there in 3 of 3 trials", rows == [3, 3, 3], str(rows))
    check("T13: `down -v` leaves nothing", not any(objects().values()), str(objects()))
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    want = sys.argv[1:] or ["T7", "T11", "T4", "T5", "T6", "T8", "T9", "T10", "T12", "T13", "T3", "T2", "T1"]
    for t in want:
        print(f"=== {t}", flush=True)
        globals()[t]()
    bad = [c for c in checks if not c[1]]
    print(f"\n{len(checks) - len(bad)} of {len(checks)} checks passed")
    sys.exit(1 if bad else 0)
