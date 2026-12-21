"""Compare the runner's 20 benchmark runs (runs.csv) with the scripted baseline (../experiment/results.csv).
Usage: python3 evidence/benchmark/analyze.py   -> prints a table and writes evidence/benchmark/comparison.md"""
import csv, itertools, os, statistics as st
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))
f = lambda x: None if x in ("", None) else float(x)

def load_runner():
    rows = []
    for r in csv.DictReader(open(os.path.join(HERE, "runs.csv"))):
        rows.append(dict(ok=r["exit"] == "0" and r["valid"] == "True", agree=r["final_agreement"] == "True", sched=10.0, start=f(r["cut_start_s"]), length=f(r["cut_length_s"]),
                         writes=f(r["writes_during_cut"]), missing=f(r["missing_on_replica"]), catch=f(r["catch_up_seconds"]), wall=f(r["wall_s"])))
    return rows

def load_baseline():
    rows = []
    for r in csv.DictReader(open(os.path.join(ROOT, "evidence/experiment/results.csv"))):
        rows.append(dict(ok=r["replica1_alive"] == "True", agree=r["final_agreement"] == "True", sched=4.0, start=f(r["cut_at_s"]), length=f(r["cut_len_s"]),
                         writes=f(r["writes_during_cut"]), missing=f(r["missing_on_replica1_at_cut_end"]), catch=f(r["catch_up_to_value_at_reconnect_s"]), wall=None, mode=r["mode"]))
    return rows

def pair_ok(a, b):
    inside = lambda r: r["agree"] and r["catch"] is not None and abs(r["length"] - 10) <= 0.5 and abs(r["start"] - r["sched"]) <= 1
    return a["agree"] == b["agree"] and inside(a) and inside(b) and abs(a["writes"] - b["writes"]) <= 2 and abs(a["catch"] - b["catch"]) <= 1

def spread(rows, k, fmt="{:.2f}"):
    v = [r[k] for r in rows if r["ok"] and r[k] is not None]
    return (fmt.format(min(v)) + " to " + fmt.format(max(v)), max(v) - min(v)) if v else ("n/a", 0)

def pairs(rows):
    p = list(itertools.combinations(rows, 2)); return sum(pair_ok(a, b) for a, b in p), len(p)

R, B = load_runner(), load_baseline(); B8 = [r for r in B if r["mode"] == "ready"]
if __name__ == "__main__":
    out = []
    for name, rows in (("Runner (20 benchmark runs)", R), ("Baseline, 8 runs, primary first", B8), ("Baseline, all 12 runs", B)):
        g, n = pairs(rows)
        out.append(f"**{name}**: " + "; ".join(f"{label} {spread(rows, k)[0]}" for k, label in (("start", "cut start"), ("length", "cut length"), ("writes", "writes during cut"), ("missing", "missing"), ("catch", "catch-up"))) + f"; pairs meeting Q1 {g} of {n}")
    w = [r["wall"] for r in R if r["wall"]]; out.append(f"Runner wall time per run: {min(w):.1f} to {max(w):.1f} s, median {st.median(w):.1f} s, n={len(w)}")
    print("\n\n".join(out)); open(os.path.join(HERE, "comparison.md"), "w").write("\n\n".join(out) + "\n")
