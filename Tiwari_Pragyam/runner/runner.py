#!/usr/bin/env python3
"""runner: run one config-driven distributed-systems lab and record the result.

    python3 runner/runner.py run labs/replicated-kv/lab.yaml [--results-dir results]

Implements run_lab from DESIGN.md Section 7 (validate, lock, start with Compose, write values,
cut one service off the network, restore it, measure catch-up, write a results file, clean up).
Needs Docker with Compose, Python 3.10+ and PyYAML.
"""
import argparse, datetime, hashlib, json, os, re, secrets, signal, subprocess as sp, sys, threading, time
import urllib.request

import yaml

VERSION = "0.1"
EXIT = {"ok": 0, "error": 1, "badlab": 2, "not_ready": 3, "nodocker": 4, "fault_error": 5,
        "busy": 6, "unwritable": 7, "invalid": 8, "interrupted": 130}
START_TOL, LEN_TOL = 1.0, 0.5     # Q1 per-run conditions: cut start within 1 s, cut length within +-0.5 s
NAME = re.compile(r"^[a-z0-9_-]{1,32}$")
MEASURES = ("writes_during_cut", "missing_on_replica", "catch_up_seconds", "final_agreement")


class LabError(Exception):
    """Lab file or Compose file rejected before anything starts (exit 2)."""


class Fail(Exception):
    """A failure that maps to an exit status."""
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status = status


# ---------------------------------------------------------------- loader and safety checks (B1)
def _num(d, key, lo, hi, default=None, integer=False, where=""):
    if key not in d:
        if default is None:
            raise LabError(f"{where}{key}: required field is missing")
        return default
    v = d[key]
    if isinstance(v, bool) or not isinstance(v, (int,) if integer else (int, float)):
        raise LabError(f"{where}{key}: must be {'an integer' if integer else 'a number'}, got {v!r}")
    if not lo <= v <= hi:
        raise LabError(f"{where}{key}: {v} is outside {lo} to {hi}")
    return v


def check_compose(path, labdir):
    """Reject Compose settings that could harm the student's machine (misuse case M1)."""
    labdir = os.path.realpath(labdir)
    try:
        with open(path) as fh:
            doc = yaml.safe_load(fh) or {}
    except (OSError, yaml.YAMLError) as e:
        raise LabError(f"{path}: cannot read Compose file: {e}")
    if "include" in doc:
        raise LabError(f"{path}: top-level 'include' is not allowed")
    for name, svc in (doc.get("services") or {}).items():
        where = f"{path}: service {name}"
        if svc.get("privileged"):
            raise LabError(f"{where}: 'privileged: true' is not allowed")
        if svc.get("network_mode") == "host":
            raise LabError(f"{where}: 'network_mode: host' is not allowed")
        for k in ("pid", "ipc"):
            if svc.get(k) == "host":
                raise LabError(f"{where}: '{k}: host' is not allowed")
        if svc.get("cap_add"):
            raise LabError(f"{where}: 'cap_add' is not allowed")
        if "extends" in svc:
            raise LabError(f"{where}: 'extends' is not allowed")
        for v in svc.get("volumes") or []:
            src = None
            if isinstance(v, str):
                head = v.split(":")[0]
                if head.startswith(("/", ".", "~")):
                    src = head
            elif isinstance(v, dict) and v.get("type") == "bind":
                src = v.get("source", "")
            if src is not None:
                full = os.path.realpath(os.path.join(labdir, os.path.expanduser(src)))
                if not (full == labdir or full.startswith(labdir + os.sep)):
                    raise LabError(f"{where}: bind mount '{src}' is outside the lab folder")
    return doc


def load_lab(path):
    """Read and validate lab.yaml; return a dict with defaults filled in. Raises LabError."""
    try:
        with open(path) as fh:
            d = yaml.safe_load(fh)
    except (OSError, yaml.YAMLError) as e:
        raise LabError(f"{path}: cannot read lab file: {e}")
    if not isinstance(d, dict):
        raise LabError(f"{path}: lab file must be a YAML mapping")
    for k in ("lab", "compose", "services", "workload", "failure", "measure"):
        if k not in d:
            raise LabError(f"{k}: required field is missing")
    if not isinstance(d["lab"], str) or not NAME.match(d["lab"]):
        raise LabError("lab: must be 1 to 32 characters from a-z 0-9 _ -")
    labdir = os.path.dirname(os.path.realpath(path))
    cpath = os.path.realpath(os.path.join(labdir, str(d["compose"])))
    if not (cpath.startswith(labdir + os.sep)) or not os.path.isfile(cpath):
        raise LabError(f"compose: '{d['compose']}' must be an existing file inside the lab folder")
    services = d["services"]
    if not isinstance(services, dict) or not services:
        raise LabError("services: must list at least one service")
    for n, s in services.items():
        if not NAME.match(str(n)):
            raise LabError(f"services.{n}: name must be 1 to 32 characters from a-z 0-9 _ -")
        if not isinstance(s, dict) or s.get("role") not in ("primary", "replica"):
            raise LabError(f"services.{n}.role: must be 'primary' or 'replica'")
    primaries = [n for n, s in services.items() if s["role"] == "primary"]
    if len(primaries) != 1:
        raise LabError(f"services: exactly one service must have role 'primary', found {len(primaries)}")
    w, f = d["workload"], d["failure"]
    if not isinstance(w, dict) or not isinstance(f, dict):
        raise LabError("workload and failure: must be mappings")
    for k in ("write_service", "write_path", "write_port", "state_path", "state_field"):
        if k not in w:
            raise LabError(f"workload.{k}: required field is missing")
    if w["write_service"] != primaries[0]:
        raise LabError(f"workload.write_service: must be the primary service '{primaries[0]}'")
    w["write_port"] = _num(w, "write_port", 1, 65535, integer=True, where="workload.")
    w["writes_per_second"] = _num(w, "writes_per_second", 1, 50, 5, True, "workload.")
    w["total_seconds"] = _num(w, "total_seconds", 5, 3600, 30, True, "workload.")
    w["state_port"] = _num(w, "state_port", 1, 65535, 8080, True, "workload.")
    if f.get("type") != "network_cut":
        raise LabError(f"failure.type: only 'network_cut' is supported, got {f.get('type')!r}")
    if f.get("target") not in services:
        raise LabError(f"failure.target: '{f.get('target')}' is not a listed service")
    if services[f["target"]]["role"] != "replica":
        raise LabError(f"failure.target: '{f['target']}' must have role 'replica'")
    f["start_after_seconds"] = _num(f, "start_after_seconds", 1, 3600, where="failure.")
    f["duration_seconds"] = _num(f, "duration_seconds", 1, 600, where="failure.")
    if f["start_after_seconds"] + f["duration_seconds"] + 5 > w["total_seconds"]:
        raise LabError("workload.total_seconds: must be at least start_after_seconds + duration_seconds + 5")
    if not isinstance(d["measure"], list) or not d["measure"] or any(m not in MEASURES for m in d["measure"]):
        raise LabError(f"measure: must be a non-empty list of {', '.join(MEASURES)}")
    t = d.setdefault("timeouts", {})
    t["ready_seconds"] = _num(t, "ready_seconds", 1, 600, 60, True, "timeouts.")
    t["catch_up_seconds"] = _num(t, "catch_up_seconds", 1, 600, 30, True, "timeouts.")
    c = d.setdefault("cleanup", {})
    c.setdefault("remove_volumes", True)
    compose_doc = check_compose(cpath, labdir)
    for n in services:
        if n not in (compose_doc.get("services") or {}):
            raise LabError(f"services.{n}: not defined in {d['compose']}")
    d["_compose_path"], d["_labdir"] = cpath, labdir
    d["_images"] = sorted({s.get("image") for s in compose_doc["services"].values() if s.get("image")})
    d["_primary"] = primaries[0]
    return d


# ---------------------------------------------------------------- docker helpers (B2)
def run(*a, cwd=None):
    return sp.run(list(a), capture_output=True, text=True, cwd=cwd)


def compose(lab, project, *a):
    return run("docker", "compose", "-p", project, "-f", lab["_compose_path"], *a, cwd=lab["_labdir"])


def check_docker():
    for cmd in (["docker", "info", "--format", "{{.ServerVersion}}"], ["docker", "compose", "version", "--short"]):
        try:
            r = run(*cmd)
        except FileNotFoundError:
            raise Fail("nodocker", "docker is not installed or not on PATH")
        if r.returncode != 0:
            raise Fail("nodocker", "docker (or docker compose) is not running: " + (r.stderr.strip().splitlines() or ["?"])[-1])


def project_objects(project):
    flt = f"label=com.docker.compose.project={project}"
    c = run("docker", "ps", "-a", "-q", "--filter", flt).stdout.split()
    v = run("docker", "volume", "ls", "-q", "--filter", flt).stdout.split()
    n = run("docker", "network", "ls", "-q", "--filter", flt).stdout.split()
    return c, v, n


def network_aliases(cid, net):
    r = run("docker", "inspect", "-f", '{{json (index .NetworkSettings.Networks "%s").Aliases}}' % net, cid)
    try:
        return [a for a in json.loads(r.stdout) or [] if a]
    except ValueError:
        return []


def alias_args(aliases):
    out = []
    for a in aliases:
        out += ["--alias", a]
    return out


def pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (ProcessLookupError, ValueError, TypeError):
        return False
    except PermissionError:
        return True


def take_lock(path, project, run_id, log):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    for _ in range(3):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                with open(path) as fh:
                    info = json.load(fh)
            except (OSError, ValueError):
                info = {}
            if pid_alive(info.get("pid")):
                raise Fail("busy", f"another run is in progress (lock file {path}, pid {info.get('pid')})")
            log(f"stale lock {path} (pid {info.get('pid')} is not running, run {info.get('run_id')}): replacing it")
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
            continue
        with os.fdopen(fd, "w") as fh:
            json.dump({"run_id": run_id, "pid": os.getpid(), "project": project,
                       "started": datetime.datetime.now(datetime.timezone.utc).isoformat()}, fh)
        return
    raise Fail("busy", f"could not take lock {path}")


class Node:
    """Reads a service's applied count with `docker exec` (works while the container is cut off)."""
    def __init__(self, lab, project):
        self.lab, self.project, self.ids = lab, project, {}

    def resolve(self):
        for n in self.lab["services"]:
            out = compose(self.lab, self.project, "ps", "-q", n).stdout.split()
            if out:
                self.ids[n] = out[0]

    def applied(self, name):
        cid = self.ids.get(name)
        if not cid:
            return None
        w = self.lab["workload"]
        r = run("docker", "exec", cid, "wget", "-qO-", "-T", "1", f"http://127.0.0.1:{w['state_port']}{w['state_path']}")
        try:
            return int(json.loads(r.stdout)[w["state_field"]])
        except (ValueError, KeyError, TypeError):
            return None


# ---------------------------------------------------------------- workload (B3)
class Workload(threading.Thread):
    """Sends values at a fixed schedule. A write is never resent: a resend could store the value twice."""
    def __init__(self, lab, t0):
        super().__init__(daemon=True)
        self.lab, self.t0, self.records, self.stop = lab, t0, [], threading.Event()

    def run(self):
        w = self.lab["workload"]
        url = f"http://127.0.0.1:{w['write_port']}{w['write_path']}"
        k = 0
        while not self.stop.is_set():
            due = self.t0 + k / w["writes_per_second"]
            if due - self.t0 >= w["total_seconds"]:
                break
            while time.monotonic() < due and not self.stop.is_set():
                time.sleep(min(0.01, max(0, due - time.monotonic())))
            if self.stop.is_set():
                break
            sent = time.monotonic() - self.t0
            try:
                req = urllib.request.Request(url, data=json.dumps({"v": k}).encode(), method="POST")
                seq = json.load(urllib.request.urlopen(req, timeout=2))["seq"]
                self.records.append({"index": k, "sent_s": sent, "acked_s": time.monotonic() - self.t0, "seq": seq})
            except Exception:
                self.records.append({"index": k, "sent_s": sent, "acked_s": None, "seq": None})
            k += 1


# ---------------------------------------------------------------- the critical operation
def tool_versions(self_hash):
    d = run("docker", "version", "--format", "{{.Server.Version}}").stdout.strip()
    c = run("docker", "compose", "version", "--short").stdout.strip()
    return {"docker": d, "compose": c, "runner": f"{VERSION}+{self_hash}"}


def check_result(res, lab):
    """Section 6 'invalid combinations': an ok run may not have a null requested measure."""
    if res["status"] != "ok":
        return
    bad = [m for m in lab["measure"] if res.get(m) is None]
    if bad:
        res["status"] = "error"
        res["notes"].append("status ok but measures are null: " + ", ".join(bad))
    elif res["cut_end_s"] is not None and res["cut_end_s"] <= res["cut_start_s"]:
        res["status"] = "error"
        res["notes"].append("cut end is not after cut start")


def write_results(res, results_dir, name):
    os.makedirs(results_dir, exist_ok=True)
    final = os.path.join(results_dir, name)
    tmp = os.path.join(results_dir, "." + name + ".tmp")
    with open(tmp, "w") as fh:
        json.dump(res, fh, indent=2)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, final)
    return final


def seed_leftover(project, log):
    """Test hook (fixture: leftover data): leave a labelled volume holding an old log entry, as if an earlier
    run had not cleaned up. The clean start of the run must remove it."""
    vol = f"{project}_primary-data"
    run("docker", "volume", "create", "--label", f"com.docker.compose.project={project}",
        "--label", "com.docker.compose.volume=primary-data", vol)
    run("docker", "run", "--rm", "-v", f"{vol}:/data", "python:3.12-alpine", "sh", "-c", "echo '\"old1\"' > /data/log.jsonl")
    log(f"test hook: seeded volume {vol} with one old entry")


def _self_hash():
    with open(__file__, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:8]


def decreasing(samples):
    """Section 6 rule on Sample: a service's applied count never decreases. samples = [(t_s, service, applied)].
    Returns the sorted names of services whose count went down between two successful reads."""
    last, bad = {}, set()
    for _, svc, val in sorted(samples, key=lambda x: x[0]):
        if val is None:
            continue
        if svc in last and val < last[svc]:
            bad.add(svc)
        last[svc] = val
    return sorted(bad)


def validity_reasons(cut_start, cut_end, scheduled, duration, initial_applied, restore_skipped=False, decreased=()):
    """Validity rule V1 (Section 2): the per-run conditions of Q1 plus a clean start and a restored cut."""
    reasons = []
    if restore_skipped or cut_end is None:
        reasons.append("cut_not_restored")
    if any(v != 0 for v in initial_applied.values()):
        reasons.append("not_clean_start")
    if decreased:
        reasons.append("applied_decreased")
    if abs(cut_start - scheduled) > START_TOL or (cut_end is not None and abs(cut_end - cut_start - duration) > LEN_TOL):
        reasons.append("timing_out_of_tolerance")
    return reasons


def run_lab(lab_path, results_dir, hooks=None):
    hooks = hooks or {}
    self_hash = _self_hash()
    run_start = time.monotonic()

    def log(msg):
        print(f"[{time.monotonic() - run_start:7.2f}s] {msg}", flush=True)

    try:
        lab = load_lab(lab_path)
    except LabError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT["badlab"]
    project = "lab-" + lab["lab"]
    run_id = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(2)
    res = {"lab": lab["lab"], "run_id": run_id,
           "run_started": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "run_finished": None, "status": "running",
           "cut_scheduled_s": lab["failure"]["start_after_seconds"], "cut_start_s": None, "cut_end_s": None,
           "writes_total": None, "writes_unconfirmed": None, "writes_during_cut": None, "missing_on_replica": None,
           "catch_up_seconds": None, "catch_up_to_current_seconds": None, "initial_applied": None, "final_applied": None,
           "final_agreement": None, "sample_count": None, "applied_decreased": None, "valid": None, "invalid_reasons": [],
           "test_hooks": sorted(k for k, v in hooks.items() if v), "tool_versions": None, "notes": []}
    lock = os.path.join(lab["_labdir"], ".runner.lock")
    marker = os.path.join(lab["_labdir"], f".runner-owned-{project}")
    have_lock = False
    node = Node(lab, project)
    wl = None
    aliases = []
    cut_done_reconnect = True   # becomes False while the target is disconnected
    net = f"{project}_default"
    target = lab["failure"]["target"]
    f = lab["failure"]

    def on_signal(signum, frame):
        raise KeyboardInterrupt()

    try:
        check_docker()
        res["tool_versions"] = tool_versions(self_hash)
        if not os.path.exists(marker):
            c, v, n = project_objects(project)
            if c or v:
                raise Fail("busy", f"project '{project}' already has containers or volumes that this runner did not create; "
                                   f"rename the lab or remove them with: docker compose -p {project} down -v")
        take_lock(lock, project, run_id, log)
        have_lock = True
        signal.signal(signal.SIGINT, on_signal)
        signal.signal(signal.SIGTERM, on_signal)
        log(f"run {run_id} lab={lab['lab']} project={project} images={', '.join(lab['_images'])}")
        down = ["down", "--remove-orphans"] + (["-v"] if lab["cleanup"]["remove_volumes"] else [])
        if hooks.get("seed_leftover"):
            seed_leftover(project, log)
        compose(lab, project, *down)
        with open(marker, "w") as fh:
            fh.write(run_id)
        log("compose up --wait")
        t_up = time.monotonic()
        up = compose(lab, project, "up", "-d", "--wait", "--wait-timeout", str(lab["timeouts"]["ready_seconds"]))
        node.resolve()
        if up.returncode != 0:
            bad = []
            for n, cid in node.ids.items():
                h = run("docker", "inspect", "-f", "{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}", cid).stdout.strip()
                if h != "healthy":
                    bad.append(n)
            who = bad[0] if bad else "a service"
            reason = f"{who} not healthy after {lab['timeouts']['ready_seconds']} s"
            res["notes"].append(reason + ": " + (up.stderr.strip().splitlines() or [""])[-1])
            res["status"] = "not_ready"
            raise Fail("not_ready", reason)
        log(f"all services healthy after {time.monotonic() - t_up:.1f} s")
        res["status"] = "running"
        samples = []   # (seconds since start, service, applied) for the Section 6 Sample record
        res["initial_applied"] = {n: node.applied(n) for n in lab["services"]}
        log(f"initial applied counts (expect all 0): {res['initial_applied']}")
        if any(v != 0 for v in res["initial_applied"].values()):
            res["notes"].append("a node held data before the workload started (not a clean start)")
        t0 = time.monotonic()
        wl = Workload(lab, t0)
        wl.start()
        log("workload started")
        wait_until(t0 + f["start_after_seconds"] + hooks.get("cut_delay", 0.0))
        aliases = network_aliases(node.ids[target], net)   # a plain reconnect would lose the service-name alias
        r = run("docker", "network", "disconnect", net, node.ids[target])
        cut_done_reconnect = False
        res["cut_start_s"] = round(time.monotonic() - t0, 2)
        if r.returncode != 0:
            raise Fail("fault_error", "network disconnect failed: " + r.stderr.strip())
        log(f"CUT: {target} disconnected at {res['cut_start_s']} s")
        wait_until(t0 + res["cut_start_s"] + f["duration_seconds"])
        p_seq = node.applied(lab["_primary"])
        t_seq = node.applied(target)
        samples += [(time.monotonic() - t0, lab["_primary"], p_seq), (time.monotonic() - t0, target, t_seq)]
        ok = False
        skip = bool(hooks.get("skip_restore"))
        if skip:
            log("test hook: restore skipped")
        for attempt in range(0 if skip else 3):
            r = run("docker", "network", "connect", *alias_args(aliases), net, node.ids[target])
            if r.returncode == 0:
                ok = True
                break
            log(f"connect attempt {attempt + 1} failed: {r.stderr.strip()}")
            time.sleep(0.5)
        t_conn = time.monotonic()
        if not ok and not skip:
            raise Fail("fault_error", "network connect failed 3 times")
        if ok:
            cut_done_reconnect = True
            res["cut_end_s"] = round(t_conn - t0, 2)
            log(f"RESTORED: {target} reconnected at {res['cut_end_s']} s (primary applied {p_seq}, {target} applied {t_seq})")
        if p_seq is not None and t_seq is not None:
            res["missing_on_replica"] = p_seq - t_seq
        deadline = t_conn + lab["timeouts"]["catch_up_seconds"]
        while time.monotonic() < deadline:
            a, b = node.applied(target), node.applied(lab["_primary"])
            now = time.monotonic()
            samples += [(now - t0, target, a), (now - t0, lab["_primary"], b)]
            if a is not None and p_seq is not None and res["catch_up_seconds"] is None and a >= p_seq:
                res["catch_up_seconds"] = round(now - t_conn, 2)
                log(f"{target} caught up to {p_seq} after {res['catch_up_seconds']} s")
            if a is not None and b is not None and res["catch_up_to_current_seconds"] is None and a == b:
                res["catch_up_to_current_seconds"] = round(now - t_conn, 2)
            if res["catch_up_seconds"] is not None and (res["catch_up_to_current_seconds"] is not None or not wl.is_alive()):
                break
            time.sleep(0.1)
        if res["catch_up_seconds"] is None:
            res["notes"].append(f"{target} did not reach {p_seq} within {lab['timeouts']['catch_up_seconds']} s")
        wl.join()
        log("workload finished")
        time.sleep(1)
        final = {n: node.applied(n) for n in lab["services"]}
        res["final_applied"] = final
        samples += [(time.monotonic() - t0, n, v) for n, v in final.items()]
        res["sample_count"] = sum(1 for x in samples if x[2] is not None)
        res["applied_decreased"] = decreasing(samples)
        res["final_agreement"] = None not in final.values() and len(set(final.values())) == 1
        acked = [x for x in wl.records if x["acked_s"] is not None]
        res["writes_total"] = len(acked)
        pf = final.get(lab["_primary"])
        res["writes_unconfirmed"] = None if pf is None else max(0, pf - len(acked))
        end = res["cut_end_s"] if res["cut_end_s"] is not None else float("inf")
        res["writes_during_cut"] = sum(1 for x in acked if res["cut_start_s"] <= x["acked_s"] <= end)
        reasons = validity_reasons(res["cut_start_s"], res["cut_end_s"], f["start_after_seconds"], f["duration_seconds"],
                                   res["initial_applied"], skip, res["applied_decreased"])
        res["invalid_reasons"] = reasons
        res["status"] = "invalid" if reasons else "ok"
    except Fail as e:
        res["status"] = e.status
        if str(e) not in " ".join(res["notes"]):
            res["notes"].append(str(e))
        print(f"error: {e}", file=sys.stderr)
    except KeyboardInterrupt:
        res["status"] = "interrupted"
        res["notes"].append("interrupted by signal")
        print("interrupted: cleaning up", file=sys.stderr)
    except Exception as e:  # noqa: BLE001
        res["status"] = "error"
        res["notes"].append(f"{type(e).__name__}: {e}")
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
    # ---- finally step; further signals are ignored so cleanup always completes
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    exit_status = res["status"]
    if wl is not None:
        wl.stop.set()
        wl.join(timeout=3)
    if not cut_done_reconnect and node.ids.get(target):
        run("docker", "network", "connect", *alias_args(aliases), net, node.ids[target])
        log("target reconnected during cleanup")
    if have_lock:
        check_result(res, lab)
        res["valid"] = res["status"] == "ok"
        if not res["valid"] and not res["invalid_reasons"]:
            res["invalid_reasons"] = [res["status"]]
        exit_status = res["status"]
        res["run_finished"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        name = f"{lab['lab']}-{run_id}.json"
        try:
            path = write_results(res, results_dir, name)
            log(f"results written to {path}")
        except OSError as e:
            print(json.dumps(res, indent=2), file=sys.stderr)
            print(f"error: cannot write results: {e}", file=sys.stderr)
            exit_status = "unwritable"
        down = ["down", "--remove-orphans"] + (["-v"] if lab["cleanup"]["remove_volumes"] else [])
        r = compose(lab, project, *down)
        if r.returncode != 0:
            print(f"warning: cleanup failed; run by hand: docker compose -p {project} down -v", file=sys.stderr)
        else:
            log("cleanup done")
        try:
            os.remove(lock)
        except FileNotFoundError:
            pass
    return EXIT.get(exit_status, 1)


def wait_until(t):
    while True:
        d = t - time.monotonic()
        if d <= 0:
            return
        time.sleep(min(d, 0.05))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="runner")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run one lab")
    r.add_argument("lab_file")
    r.add_argument("--results-dir", default="results")
    t = r.add_argument_group("test-only options for the test fixtures; never use them for a real result")
    t.add_argument("--test-cut-delay", type=float, default=0.0, metavar="S", help="apply the cut S seconds late")
    t.add_argument("--test-skip-restore", action="store_true", help="never restore the link")
    t.add_argument("--test-seed-leftover", action="store_true", help="leave an old volume with data before the clean start")
    sub.add_parser("version")
    a = ap.parse_args(argv)
    if a.cmd == "version":
        print(VERSION + "+" + _self_hash())
        return 0
    return run_lab(a.lab_file, a.results_dir, {"cut_delay": a.test_cut_delay, "skip_restore": a.test_skip_restore,
                                               "seed_leftover": a.test_seed_leftover})


if __name__ == "__main__":
    sys.exit(main())
