"""Benchmark: N consecutive normal runs of the default lab, each timed from outside (monotonic clock around the whole
`runner run` process, so startup and cleanup are included). Every run is kept: its log, its results file, and a row in runs.csv.
Usage: python3 scripts/benchmark.py [N=20] [OUTDIR=evidence/benchmark]     (about 40 s per run)"""
import csv, glob, itertools, json, os, platform, re, statistics as st, subprocess as sp, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = int(sys.argv[1]) if len(sys.argv) > 1 else 20
OUT = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else os.path.join(ROOT, "evidence", "benchmark")
LAB = os.path.join(ROOT, "labs", "replicated-kv", "lab.yaml")
PROJECT = "lab-replicated-kv"
FIELDS = ["run", "exit", "wall_s", "status", "valid", "ready_s", "cut_start_s", "cut_end_s", "cut_length_s", "writes_total", "writes_during_cut",
          "missing_on_replica", "catch_up_seconds", "catch_up_to_current_seconds", "final_agreement", "leftovers"]


def leftovers():
    flt = f"label=com.docker.compose.project={PROJECT}"
    n = 0
    for cmd in (["ps", "-a", "-q"], ["network", "ls", "-q"], ["volume", "ls", "-q"]):
        n += len(sp.run(["docker", *cmd, "--filter", flt], capture_output=True, text=True).stdout.split())
    return n


def pair_ok(a, b):
    """Q1: two runs are comparable if they agree and each is inside the timing tolerance, writes differ by at most 2, catch-up by at most 1 s."""
    inside = lambda r: r["final_agreement"] and r["catch_up_seconds"] is not None and abs(r["cut_length_s"] - 10) <= 0.5 and abs(r["cut_start_s"] - 10) <= 1
    return inside(a) and inside(b) and abs(a["writes_during_cut"] - b["writes_during_cut"]) <= 2 and abs(a["catch_up_seconds"] - b["catch_up_seconds"]) <= 1


def summarize(rows, path):
    ok = [r for r in rows if r["exit"] == 0 and r["valid"]]
    col = lambda k: [r[k] for r in ok if r[k] is not None]
    line = lambda name, k, f="{:.2f}": f"{name}: min {f.format(min(col(k)))} / median {f.format(st.median(col(k)))} / max {f.format(max(col(k)))} (n={len(col(k))})"
    pairs = list(itertools.combinations(ok, 2)); good = sum(pair_ok(a, b) for a, b in pairs)
    out = [f"runs: {len(rows)}; valid: {len(ok)}; unsuccessful: {len(rows) - len(ok)}",
           line("run time s (command start to exit)", "wall_s", "{:.1f}"), line("ready s", "ready_s", "{:.1f}"), line("cut start s", "cut_start_s"),
           line("cut length s", "cut_length_s"), line("writes during cut", "writes_during_cut", "{:.0f}"), line("missing on replica1 at reconnect", "missing_on_replica", "{:.0f}"),
           line("catch-up s", "catch_up_seconds"), f"final agreement true: {sum(1 for r in ok if r['final_agreement'])} of {len(ok)}",
           f"runs with 0 leftovers: {sum(1 for r in rows if r['leftovers'] == 0)} of {len(rows)}",
           f"run pairs meeting all Q1 conditions: {good} of {len(pairs)}"]
    open(path, "w").write("\n".join(out) + "\n"); print("\n".join(out))


def main():
    os.makedirs(os.path.join(OUT, "logs"), exist_ok=True); os.makedirs(os.path.join(OUT, "results"), exist_ok=True)
    env = [f"python {platform.python_version()}, {platform.platform()}, {os.cpu_count()} CPUs"]
    for cmd in (["docker", "version", "--format", "docker {{.Server.Version}}"], ["docker", "compose", "version", "--short"], ["docker", "info", "--format", "docker VM: {{.NCPU}} CPUs, {{.MemTotal}} bytes"]):
        env.append(sp.run(cmd, capture_output=True, text=True).stdout.strip())
    open(os.path.join(OUT, "environment.txt"), "w").write("\n".join(env) + "\n")
    rows = []
    for i in range(1, N + 1):
        t = time.monotonic()
        p = sp.run([sys.executable, os.path.join(ROOT, "runner", "runner.py"), "run", LAB, "--results-dir", os.path.join(OUT, "results")], capture_output=True, text=True)
        wall = time.monotonic() - t
        open(os.path.join(OUT, "logs", f"run{i:02d}.txt"), "w").write(p.stdout + p.stderr)
        files = sorted(glob.glob(os.path.join(OUT, "results", "*.json")), key=os.path.getmtime)
        r = json.load(open(files[-1])) if files else {}
        m = re.search(r"all services healthy after ([0-9.]+) s", p.stdout)
        cl = None if r.get("cut_end_s") is None else round(r["cut_end_s"] - r["cut_start_s"], 2)
        row = dict(run=i, exit=p.returncode, wall_s=round(wall, 1), status=r.get("status"), valid=r.get("valid"), ready_s=float(m.group(1)) if m else None,
                   cut_start_s=r.get("cut_start_s"), cut_end_s=r.get("cut_end_s"), cut_length_s=cl, writes_total=r.get("writes_total"),
                   writes_during_cut=r.get("writes_during_cut"), missing_on_replica=r.get("missing_on_replica"), catch_up_seconds=r.get("catch_up_seconds"),
                   catch_up_to_current_seconds=r.get("catch_up_to_current_seconds"), final_agreement=r.get("final_agreement"), leftovers=leftovers())
        rows.append(row); print(row, flush=True)
    with open(os.path.join(OUT, "runs.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS); w.writeheader(); w.writerows(rows)
    summarize(rows, os.path.join(OUT, "summary.txt"))


if __name__ == "__main__":
    main()
