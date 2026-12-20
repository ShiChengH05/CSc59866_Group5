# predict_and_compare.py
# Core workflow: 3-lag chronological series -> predict_resource_demand
# -> reactive / point / interval policies -> in-process capacity -> metrics + Q1.
# CSV is NOT committed; pass at runtime with --csv or MSRESOURCE_CSV.

import os
import argparse
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor

HORIZON = 60
INTERVAL_MULT = 1.3
THRESHOLD = 0.80
DT_MAX = 30.0
REACTIVE_STARTUP_LAG = 6
COOLDOWN_LIMIT = 6
PER_POD_CAPACITY = 1.0


def resolve_csv_path(csv_path=None):
    here = os.path.dirname(os.path.abspath(__file__))
    cands = []
    if csv_path:
        cands.append(csv_path)
    env = os.environ.get("MSRESOURCE_CSV")
    if env:
        cands.append(env)
    cands += [
        os.path.join(here, "sample_input.csv"),
        os.path.join(here, "data", "sample_input.csv"),
        "sample_input.csv",
        "data/sample_input.csv",
        "MSResource_0.csv",
        "/content/MSResource_0.csv",
    ]
    for c in cands:
        if c and os.path.exists(c):
            return c
    return None


def load_series(path, n=252):
    df = pd.read_csv(path)
    cols = {c.lower(): c for c in df.columns}
    tcol = cols.get("timestamp") or cols.get("time") or df.columns[0]
    ccol = cols.get("cpu_usage") or cols.get("instance_cpu_usage") or df.columns[-1]
    df = df[[tcol, ccol]].rename(columns={tcol: "timestamp", ccol: "cpu_usage"})
    return df.tail(n).reset_index(drop=True)


def build_lag_rows(df, k=3):
    rows = []
    for i in range(len(df)):
        t = float(df.loc[i, "timestamp"])
        dt = (t - float(df.loc[i - 1, "timestamp"])) if i > 0 else DT_MAX
        actual = float(df.loc[i, "cpu_usage"])
        if dt > DT_MAX:
            rows.append({"t": t, "status": "STALE_DROPPED", "features": None, "actual": actual})
            continue
        lags = [float(df.loc[i - kk, "cpu_usage"]) if i - kk >= 0 else np.nan
                for kk in range(1, k + 1)]
        if any(np.isnan(lags)):
            continue
        rows.append({"t": t, "status": "COMMITTED",
                     "features": np.array([[lags[0], lags[1], lags[2]]], dtype=float),
                     "actual": actual})
    return rows


def predict_resource_demand(features, model, horizon=HORIZON):
    if horizon != 60:
        raise ValueError("Horizon must be fixed at 60 seconds.")
    if features is None or not isinstance(features, np.ndarray) or features.ndim != 2:
        raise TypeError("features must be a 2D NumPy ndarray.")
    if features.shape[1] != 3:
        raise ValueError("FEATURE_DIMENSION_MISMATCH: expected 3 lag columns.")
    try:
        point = float(model.predict(features)[0])
        tree_preds = np.array([tree.predict(features)[0] for tree in model.estimators_])
        upper = float(point + INTERVAL_MULT * np.std(tree_preds))
        return point, upper
    except ValueError as e:
        raise ValueError(f"FEATURE_DIMENSION_MISMATCH: {e}")


def replicas_needed(demand):
    """ceil(demand / (80% * per-pod capacity)), at least 1."""
    return max(1, int(np.ceil(demand / (THRESHOLD * PER_POD_CAPACITY))))


class Capacity:
    """In-process KWOK proxy: startup lag + cooldown."""
    def __init__(self, initial=1):
        self.replicas = initial
        self.pending = []      # (ready_cycle, delta)
        self.cool = 0
        self.cycle = 0

    def step(self, desired):
        self.cycle += 1
        # scale-up: schedule after REACTIVE_STARTUP_LAG cycles
        if desired > self.replicas and not self.pending:
            self.pending.append((self.cycle + REACTIVE_STARTUP_LAG, desired - self.replicas))
        still = []
        for ready_at, delta in self.pending:
            if self.cycle >= ready_at:
                self.replicas += delta
            else:
                still.append((ready_at, delta))
        self.pending = still
        # scale-down: after COOLDOWN_LIMIT stable cycles
        if desired < self.replicas:
            self.cool += 1
            if self.cool >= COOLDOWN_LIMIT:
                self.replicas = desired
                self.cool = 0
        else:
            self.cool = 0
        return self.replicas


def longest_streak(flags):
    best = cur = 0
    for f in flags:
        cur = cur + 1 if f else 0
        best = max(best, cur)
    return best


def run_policy(rows, model, policy):
    """Reactive HPA observes the PREVIOUS cycle's demand (last scrape) and
    reacts only when that exceeds the 80% threshold. Point / interval use the forecast.
    """
    cap = Capacity(1)
    cycles = []
    prev_actual = None

    for r in rows:
        if r["status"] == "STALE_DROPPED":
            observed = prev_actual if prev_actual is not None else r["actual"]
            desired = replicas_needed(observed)
        else:
            try:
                p, u = predict_resource_demand(r["features"], model)
                if policy == "reactive":
                    observed = prev_actual if prev_actual is not None else r["actual"]
                    # threshold: react only when observed > 80%
                    desired = replicas_needed(observed) if observed > THRESHOLD else 1
                elif policy == "point":
                    desired = replicas_needed(p)
                else:  # interval
                    desired = replicas_needed(u)
            except ValueError:
                observed = prev_actual if prev_actual is not None else r["actual"]
                desired = replicas_needed(observed)

        reps = cap.step(desired)
        capacity = reps * PER_POD_CAPACITY
        cycles.append({"t": r["t"], "violation": r["actual"] > capacity,
                       "shortfall": max(0.0, r["actual"] - capacity), "replicas": reps})
        prev_actual = r["actual"]

    viol = [c for c in cycles if c["violation"]]
    return {
        "violations": len(viol),
        "mean_shortfall": (sum(c["shortfall"] for c in viol) / len(viol)) if viol else 0.0,
        "duration": longest_streak([c["violation"] for c in cycles]),
        "resource_time": sum(c["replicas"] * 30 for c in cycles),
    }


def main(csv_path=None):
    path = resolve_csv_path(csv_path)
    if not path:
        raise FileNotFoundError(
            "No CSV found. Pass --csv path (e.g. sample_input.csv) or set MSRESOURCE_CSV.")
    print(f"[data] loading trace from: {path}")
    df = load_series(path, n=252)
    rows = build_lag_rows(df, k=3)

    X, y = [], []
    for i, r in enumerate(rows):
        if r["status"] == "COMMITTED" and i + 2 < len(rows) and rows[i + 2]["status"] == "COMMITTED":
            X.append(r["features"][0])
            y.append(rows[i + 2]["actual"])
    if len(X) < 5:
        raise RuntimeError("not enough feature rows to train (need >= 5)")
    model = RandomForestRegressor(n_estimators=10, random_state=42).fit(np.array(X), np.array(y))

    p, u = predict_resource_demand(np.array([[0.40, 0.42, 0.45]]), model)
    print(f"[example] predict_resource_demand([[0.40,0.42,0.45]], 60) -> ({p:.3f}, {u:.3f})")

    res = {pol: run_policy(rows, model, pol) for pol in ["reactive", "point", "interval"]}
    print(f"\n[source] {path}")
    print(f"{'policy':9s} {'viol':>5s} {'dur':>5s} {'mag':>7s} {'rtime':>9s}")
    for pol, s in res.items():
        print(f"{pol:9s} {s['violations']:5d} {s['duration']:5.2f} "
              f"{s['mean_shortfall']:7.4f} {s['resource_time']:9d}")

    rv, iv = res["reactive"]["violations"], res["interval"]["violations"]
    rd, idu = res["reactive"]["duration"], res["interval"]["duration"]
    cost = (res["interval"]["resource_time"] - res["point"]["resource_time"]) / max(1, res["point"]["resource_time"])
    count_red = (rv - iv) / rv * 100 if rv else 0.0
    dur_red = (rd - idu) / rd * 100 if rd else 0.0
    verdict = "PASSED" if (count_red >= 20 and cost <= 0.10) else "FAILED"
    print(f"\nQ1: count {count_red:.1f}% | duration {dur_red:.1f}% | "
          f"cost vs point {cost*100:.2f}% | {verdict}")

    print("\n[fallback] shape mismatch:")
    try:
        predict_resource_demand(np.array([[0.40, 0.42]]), model)
    except ValueError as e:
        print("  ", e, "-> reactive HPA for that cycle")
    print("[fallback] stale record (dt > 30s): STALE_DROPPED -> reactive HPA")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=None, help="path to CSV (e.g. sample_input.csv)")
    args = ap.parse_args()
    main(args.csv)