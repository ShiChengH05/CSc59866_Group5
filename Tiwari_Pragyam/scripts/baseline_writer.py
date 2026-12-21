"""Used only for the hand-operated baseline (evidence/baseline/procedure.md): sends the same workload as the runner
(5 writes per second for 30 s) to the primary and prints the time of "writing now" so a person can time the commands."""
import json, time, urllib.request
URL = "http://127.0.0.1:18080/put"
print("writing now", flush=True)
t0 = time.monotonic(); acked = 0
for k in range(150):
    while time.monotonic() < t0 + k / 5: time.sleep(0.005)
    try:
        urllib.request.urlopen(urllib.request.Request(URL, data=json.dumps({"v": k}).encode(), method="POST"), timeout=2).read(); acked += 1
    except Exception:
        pass
print(f"done: {acked} of 150 writes acknowledged after {time.monotonic() - t0:.1f} s", flush=True)
