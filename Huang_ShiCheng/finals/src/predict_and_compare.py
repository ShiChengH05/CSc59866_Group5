# predict_and_compare.py
# Core workflow (CPU utilization fraction, 0..1 units):
# 3-lag chronological series -> predict_resource_demand (RF, 1.3 multiplier)
# -> reactive / point / interval policies -> startup lag (6) + cooldown (6)
# -> violations, shortfall magnitude/duration, over-provisioning %, cost, Q1.
# Also enforces F4 freshness (dt > 30s -> STALE_DROPPED) and demonstrates both fallbacks.

import os
import time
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
WINDOW_SIZE = 3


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


def load_series(path, n=None):
    df = pd.read_csv(path)
    cols = {c.lower(): c for c in df.columns}
    tcol = cols.get("timestamp") or cols.get("time") or df.columns[0]
    ccol = (cols.get("cpu_usage") or cols.get("instance_cpu_usage")
            or cols.get("cpu") or df.columns[-1])
    out = df[[tcol, ccol]].rename(columns={tcol: "timestamp", ccol: "instance_cpu_usage"})
    if "msinstanceid" in cols:
        out["msinstanceid"] = df[cols["msinstanceid"]]
    else:
        out["msinstanceid"] = "instance_0"
    out = out.sort_values(["msinstanceid", "timestamp"]).reset_index(drop=True)
    if n:
        out = out.tail(n).reset_index(drop=True)
    return out


# ---------- F4 freshness guard ----------
def check_freshness(df, max_dt=DT_MAX):
    """Per row: COMMITTED if dt <= 30s, else STALE_DROPPED (first row of a series is COMMITTED).
    Enforces F4: reject stale metric data (dt > 30.0s)."""
    df = df.sort_values(["msinstanceid", "timestamp"]).copy()
    df["dt"] = df.groupby("msinstanceid")["timestamp"].diff()
    df["status"] = np.where(
        (df["dt"].isna()) | (df["dt"] <= max_dt), "COMMITTED", "STALE_DROPPED")
    return df


def build_windows(df, window=WINDOW_SIZE):
    """Drop STALE_DROPPED rows (F4), then build 3-lag windows."""
    df = check_freshness(df)
    df = df[df["status"] == "COMMITTED"].reset_index(drop=True)

    X, y = [], []
    for _, group in df.groupby("msinstanceid"):
        vals = group["instance_cpu_usage"].values.astype(float)
        if len(vals) > 0 and vals.max() > 1.0:
            vals = vals / 100.0
        if len(vals) > window:
            for i in range(len(vals) - window):
                X.append(vals[i:i + window])
                y.append(vals[i + window])
    return np.array(X), np.array(y)


def predict_resource_demand(features, model, horizon=HORIZON):
    if horizon != 60:
        raise ValueError("Horizon must be fixed at 60 seconds (2 cycles).")
    if features is None or not isinstance(features, np.ndarray):
        raise TypeError("Features input must be a valid 2D NumPy ndarray.")
    if features.ndim != 2 or features.shape[1] != WINDOW_SIZE:
        raise ValueError("FEATURE_DIMENSION_MISMATCH: expected 3 lag columns.")
    try:
        point = float(model.predict(features)[0])
        tree_preds = np.array([tree.predict(features)[0] for tree in model.estimators_])
        upper = float(point + INTERVAL_MULT * np.std(tree_preds))
        return point, upper
    except ValueError as e:
        raise ValueError(f"FEATURE_DIMENSION_MISMATCH: {e}")


def get_metrics(allocations, actual_demands, is_predictive=True):
    allocations = np.asarray(allocations, dtype=float)
    actual_demands = np.asarray(actual_demands, dtype=float)
    safe = np.maximum(actual_demands, 1e-5)
    over = np.maximum(0.0, allocations - actual_demands)
    over_pct = float(np.mean(over / safe) * 100.0)

    if is_predictive:
        err = allocations - actual_demands
        mae = float(np.mean(np.abs(err)))
        rmse = float(np.sqrt(np.mean(err ** 2)))
    else:
        mae = rmse = None

    shortfalls = np.maximum(0.0, actual_demands - allocations)
    active = shortfalls[shortfalls > 0]
    if len(active) == 0:
        mean_mag = max_mag = mean_dur = max_dur = 0.0
    else:
        mean_mag = float(np.mean(active))
        max_mag = float(np.max(active))
        flags = (shortfalls > 0).astype(int)
        durs, streak = [], 0
        for v in flags:
            if v == 1:
                streak += 1
            elif streak > 0:
                durs.append(streak)
                streak = 0
        if streak > 0:
            durs.append(streak)
        mean_dur = float(np.mean(durs)) if durs else 0.0
        max_dur = float(np.max(durs)) if durs else 0.0

    return over_pct, mae, rmse, mean_mag, max_mag, mean_dur, max_dur


def run_trace_simulation(X_test, y_test, model, max_cycles=1000):
    cycles = min(max_cycles, len(X_test))
    target_utilization = THRESHOLD

    baseline = float(min(y_test[:min(3, len(y_test))]))
    reactive_replicas = max(1, int(np.ceil(baseline / target_utilization)))
    point_replicas = reactive_replicas
    interval_replicas = reactive_replicas

    print(f"[debug] baseline={baseline:.3f} | initial replicas={reactive_replicas} "
          f"| initial reactive capacity={reactive_replicas * target_utilization:.3f} "
          f"| max test demand={max(y_test):.3f}")

    reactive_cool = point_cool = interval_cool = 0
    pending_reactive = []
    reactive_allocs, point_allocs, interval_allocs, actual_demands = [], [], [], []
    reactive_viol = point_viol = interval_viol = fallbacks = 0

    t0 = time.perf_counter()
    for cycle in range(cycles):
        features = X_test[cycle].reshape(1, -1)
        actual = float(y_test[cycle])
        actual_demands.append(actual)

        while pending_reactive and pending_reactive[0][0] <= cycle:
            _, mature = pending_reactive.pop(0)
            reactive_replicas = max(reactive_replicas, mature)

        # A) Reactive HPA
        reactive_cap_before = reactive_replicas * target_utilization
        if actual > reactive_cap_before:
            reactive_viol += 1
            ratio = actual / reactive_cap_before
            desired = int(np.ceil(reactive_replicas * ratio))
            target_replicas = max(reactive_replicas + 1, desired)
            pending_reactive.append((cycle + REACTIVE_STARTUP_LAG, target_replicas))
            reactive_cool = 0
        else:
            reactive_cool += 1
            if reactive_cool >= COOLDOWN_LIMIT and not pending_reactive:
                desired = max(1, int(np.ceil(actual / target_utilization)))
                reactive_replicas = max(1, int(0.9 * reactive_replicas + 0.1 * desired))
        reactive_allocs.append(reactive_replicas * target_utilization)

        # B) Point / interval
        try:
            point_fc, upper_fc = predict_resource_demand(features, model, HORIZON)
        except ValueError:
            fallbacks += 1
            point_fc = upper_fc = actual

        raw_point = max(1, int(np.ceil(point_fc / target_utilization)))
        if raw_point > point_replicas:
            point_replicas = raw_point
            point_cool = 0
        else:
            point_cool += 1
            if point_cool >= COOLDOWN_LIMIT and raw_point < point_replicas:
                point_replicas = raw_point
        point_cap = point_replicas * target_utilization
        point_allocs.append(point_cap)
        if actual > point_cap:
            point_viol += 1

        raw_interval = max(1, int(np.ceil(upper_fc / target_utilization)))
        if raw_interval > interval_replicas:
            interval_replicas = raw_interval
            interval_cool = 0
        else:
            interval_cool += 1
            if interval_cool >= COOLDOWN_LIMIT and raw_interval < interval_replicas:
                interval_replicas = raw_interval
        interval_cap = interval_replicas * target_utilization
        interval_allocs.append(interval_cap)
        if actual > interval_cap:
            interval_viol += 1

    duration = time.perf_counter() - t0

    r = get_metrics(reactive_allocs, actual_demands, is_predictive=False)
    p = get_metrics(point_allocs, actual_demands, is_predictive=True)
    i = get_metrics(interval_allocs, actual_demands, is_predictive=True)

    total_point_cost = np.sum(point_allocs)
    total_interval_cost = np.sum(interval_allocs)
    cost_diff_pct = ((total_interval_cost - total_point_cost) / total_point_cost) * 100.0
    constraint_passed = cost_diff_pct <= 10.0

    print(f"\nExecution Time: {duration:.4f}s | Fallbacks: {fallbacks}")
    print("==================================================================================")
    print("                    KUBERNETES AUTOSCALER REPORT (30s Cycles)                     ")
    print("==================================================================================")
    print(f"{'Metric':<32} | {'Reactive HPA':<14} | {'Point Pred':<12} | {'Interval Pred':<12}")
    print("-" * 86)
    print(f"{'Avg Over-Provisioning (%)':<32} | {r[0]:>13.2f}% | {p[0]:>11.2f}% | {i[0]:>11.2f}%")
    print(f"{'SLO Violations':<32} | {reactive_viol:>14} | {point_viol:>12} | {interval_viol:>12}")
    print(f"{'Mean Absolute Error (MAE)':<32} | {'N/A (Control)':>14} | {p[1]:>12.4f} | {i[1]:>12.4f}")
    print(f"{'Root Mean Sq Error (RMSE)':<32} | {'N/A (Control)':>14} | {p[2]:>12.4f} | {i[2]:>12.4f}")
    print(f"{'Mean Shortfall Magnitude':<32} | {r[3]:>14.4f} | {p[3]:>12.4f} | {i[3]:>12.4f}")
    print(f"{'Max Shortfall Magnitude':<32} | {r[4]:>14.4f} | {p[4]:>12.4f} | {i[4]:>12.4f}")
    print(f"{'Mean Shortfall Duration (Cycles)':<32} | {r[5]:>14.2f} | {p[5]:>12.2f} | {i[5]:>12.2f}")
    print(f"{'Max Shortfall Duration (Cycles)':<32} | {r[6]:>14.2f} | {p[6]:>12.2f} | {i[6]:>12.2f}")
    print("==================================================================================")
    print(f"Cost Constraint Check (Interval vs Point Cost <= +10%): {cost_diff_pct:.2f}% -> PASSED: {constraint_passed}")
    print("==================================================================================")

    count_red = (reactive_viol - interval_viol) / reactive_viol * 100 if reactive_viol else 0.0
    dur_red = (r[5] - i[5]) / r[5] * 100 if r[5] else 0.0
    q1 = "PASSED" if (count_red >= 20 and cost_diff_pct <= 10.0) else "FAILED"
    print(f"Q1: count {count_red:.1f}% | duration {dur_red:.1f}% | cost vs point {cost_diff_pct:.2f}% | {q1}")


def main(csv_path=None):
    path = resolve_csv_path(csv_path)
    if not path:
        raise FileNotFoundError(
            "No CSV found. Pass --csv path (e.g. sample_input.csv) or set MSRESOURCE_CSV.")
    print(f"[data] loading trace from: {path}")
    df = load_series(path)

    fresh = check_freshness(df)
    n_stale = int((fresh["status"] == "STALE_DROPPED").sum())
    print(f"[freshness] rows={len(fresh)} | STALE_DROPPED={n_stale} | COMMITTED={len(fresh) - n_stale}")

    X, y = build_windows(df, WINDOW_SIZE)
    if len(X) < 10:
        raise RuntimeError("not enough windows to train (need >= 10)")

    split_idx = int(len(X) * 0.70)
    X_train, y_train = X[:split_idx], y[:split_idx]
    X_test, y_test = X[split_idx:], y[split_idx:]
    print(f"Training samples: {len(X_train)} | Test samples: {len(X_test)}")

    model = RandomForestRegressor(n_estimators=50, random_state=42, n_jobs=-1)
    model.fit(X_train, y_train)

    point, upper = predict_resource_demand(X_test[0].reshape(1, -1), model, HORIZON)
    print(f"[example] predict_resource_demand(X_test[0], 60) -> ({point:.3f}, {upper:.3f})")

    run_trace_simulation(X_test, y_test, model, max_cycles=1000)

    # ---- Fallback 1: shape mismatch (real test) ----
    print("\n[fallback] shape mismatch:")
    try:
        predict_resource_demand(np.array([[0.40, 0.42]]), model, HORIZON)
    except ValueError as e:
        print("  ", e, "-> reactive HPA for that cycle")

    # ---- Fallback 2: stale record (REAL test — feed a 45 s gap) ----
    print("\n[fallback] stale record (dt > 30s):")
    stale_df = pd.DataFrame({
        "timestamp": [0.0, 30.0, 75.0],          # dt = 30 (ok) then 45 (stale)
        "instance_cpu_usage": [0.45, 0.46, 0.50],
        "msinstanceid": ["instance_0"] * 3,
    })
    stale_checked = check_freshness(stale_df)
    print(stale_checked[["timestamp", "dt", "status"]].to_string(index=False))
    stale_rows = stale_checked[stale_checked["status"] == "STALE_DROPPED"]
    if len(stale_rows):
        print(f"  -> {len(stale_rows)} row(s) STALE_DROPPED -> reactive HPA for that cycle")
    else:
        print("  -> no stale row detected")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=None, help="path to CSV (e.g. sample_input.csv)")
    args = ap.parse_args()
    main(args.csv)