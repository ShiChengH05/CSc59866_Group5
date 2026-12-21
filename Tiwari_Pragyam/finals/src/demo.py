#!/usr/bin/env python3
"""Demo driver for the video: input (lab.yaml) -> actions (runner) -> outcome (results file), expected vs observed.
Usage: python3 demo.py [lab.yaml] [--duration SECONDS]   (needs Docker running and `pip install -r requirements.txt`)"""
import glob, json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
lab = os.path.join(HERE, "labs", "replicated-kv", "lab.yaml")
args = sys.argv[1:]
extra = []
if "--duration" in args:
    i = args.index("--duration")
    d = args[i + 1]
    tmp = tempfile.mkdtemp(dir=os.path.join(HERE, "labs"))       # copy of the lab with one changed field (F5)
    for f in ("compose.yaml", "node.py"):
        shutil.copy(os.path.join(HERE, "labs", "replicated-kv", f), tmp)
    txt = open(lab).read()
    import re
    txt = re.sub(r"duration_seconds:\s*\d+", f"duration_seconds: {d}", txt)
    lab = os.path.join(tmp, "lab.yaml")
    open(lab, "w").write(txt)
    args = args[:i] + args[i + 2:]
if args:
    lab = args[0]
print("INPUT  lab file:", lab)
print(open(lab).read())
out = tempfile.mkdtemp()
code = subprocess.call([sys.executable, os.path.join(HERE, "runner", "runner.py"), "run", lab, "--results-dir", out])
r = json.load(open(glob.glob(os.path.join(out, "*.json"))[0]))
dur = (r["cut_end_s"] or 0) - (r["cut_start_s"] or 0)
rows = [
    ("exit code", "0", code, code == 0),
    ("status / valid", "ok / true", f"{r['status']} / {r['valid']}", r["status"] == "ok" and r["valid"]),
    ("cut start (s)", "10 +- 1", r["cut_start_s"], r["cut_start_s"] is not None and abs(r["cut_start_s"] - r["cut_scheduled_s"]) <= 1),
    ("cut length (s)", "10 +- 0.5 (or requested)", round(dur, 2), None),
    ("writes during cut", "45 to 55", r["writes_during_cut"], r["writes_during_cut"] is not None and 45 <= r["writes_during_cut"] <= 55),
    ("missing on replica1 at reconnect", "45 to 55", r["missing_on_replica"], r["missing_on_replica"] is not None and 45 <= r["missing_on_replica"] <= 55),
    ("catch-up (s)", "<= 1", r["catch_up_seconds"], r["catch_up_seconds"] is not None and r["catch_up_seconds"] <= 1),
    ("all nodes equal at end", "true", r["final_agreement"], r["final_agreement"] is True),
    ("initial counts (clean start)", "all 0", r["initial_applied"], all(v == 0 for v in (r["initial_applied"] or {"x": 1}).values())),
    ("applied count ever decreased", "none", r.get("applied_decreased"), r.get("applied_decreased") == []),
]
print("\nOUTCOME  expected vs observed")
for name, exp, obs, ok in rows:
    print(f"  {name:36s} expected {exp:24s} observed {str(obs):40s} {'' if ok is None else ('OK' if ok else 'DIFFERS')}")
left = subprocess.run("docker ps -a --filter label=com.docker.compose.project=lab-replicated-kv -q", shell=True, capture_output=True, text=True).stdout.split()
print(f"  {'containers left behind':36s} expected {'0':24s} observed {len(left)}")
if "--duration" in sys.argv:
    shutil.rmtree(os.path.dirname(lab), ignore_errors=True)
shutil.rmtree(out, ignore_errors=True)
sys.exit(code)
