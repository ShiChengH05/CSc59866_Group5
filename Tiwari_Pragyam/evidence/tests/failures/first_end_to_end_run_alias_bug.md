# First end-to-end run (runner 0.1+6aa565e8): failed, root cause found

Command: `python3 runner/runner.py run labs/replicated-kv/lab.yaml --results-dir <dir>`; raw result: [first_end_to_end_run_alias_bug.json](first_end_to_end_run_alias_bug.json).

Console log of that run:

```
[   1.92s] run 20261221T040354Z-aade lab=replicated-kv project=lab-replicated-kv images=python:3.12-alpine
[   5.64s] all services healthy after 3.7 s
[  15.76s] CUT: replica1 disconnected at 10.12 s
[  25.94s] RESTORED: replica1 reconnected at 20.3 s (primary applied 101, replica1 applied 51)
[  56.00s] workload finished        <- 30 s of waiting for catch-up that never came
[  57.20s] results written ...
[  59.90s] cleanup done
```

Observed: replica1 stayed at 51 applied while the primary reached 150; `catch_up_seconds` null; `final_agreement` false; status `error` (the runner's own check rejected `ok` with a null measure). Cleanup still ran.

Cause (reproduced separately with a throwaway container): Compose gives each container a network alias equal to its service name. `docker network disconnect` then plain `docker network connect` loses that alias (`["alias1"]` before, `[]` after), so the primary could no longer resolve `replica1`. `docker network connect --alias alias1 ...` restores it. My earlier experiments did not see this because they started containers with `docker run --name`, where the name itself is the DNS name.

Fix: record the target's aliases before the cut and replay them with `--alias` on reconnect (`network_aliases`, `alias_args` in `runner/runner.py`).
