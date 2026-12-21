"""Load a lab YAML file and check required fields (Section 5 of DESIGN.md). Needs PyYAML."""
import sys, yaml
REQ_TOP = ["lab", "compose", "services", "failure", "measure", "workload"]
REQ_FAIL = ["type", "target", "start_after_seconds", "duration_seconds"]
REQ_WORK = ["write_service", "write_path", "state_path", "state_field"]
def check(path):
    d = yaml.safe_load(open(path)); errs = [f"missing {k}" for k in REQ_TOP if k not in d]
    for k in REQ_FAIL:
        if k not in d.get("failure", {}): errs.append(f"missing failure.{k}")
    for k in REQ_WORK:
        if k not in d.get("workload", {}): errs.append(f"missing workload.{k}")
    if d.get("failure", {}).get("type") not in (None, "network_cut"): errs.append("unsupported failure.type")
    if d.get("failure", {}).get("target") not in d.get("services", {}): errs.append("failure.target is not a listed service")
    return errs
if __name__ == "__main__":
    e = check(sys.argv[1]); print("OK" if not e else "; ".join(e)); sys.exit(1 if e else 0)
