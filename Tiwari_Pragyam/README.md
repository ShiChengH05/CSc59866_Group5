# Reproducible lab runner (prototype 0.1)

Runs one distributed-systems lab from a YAML file: starts the services, waits until they are healthy,
cuts one service off the network on schedule, restores it, measures what happened, writes one results
file, and removes everything. First lab: a three-node replicated log (`labs/replicated-kv/`) with a
10-second network cut. Design: [DESIGN.md](DESIGN.md).

## Requirements

- Docker with Compose v2 (`docker compose version`), running. Tested: macOS, Docker Desktop 29.2.1, Compose 5.0.2.
- Python 3.10 or later and PyYAML: `python3 -m pip install pyyaml` (a virtual environment is fine).
- Free local port 18080 (the lab's primary publishes it on 127.0.0.1) and about 100 MB for the `python:3.12-alpine` image.
- Windows and Linux are **not yet tested** (assumption A2); the CI workflow is meant to give a Linux result.

## Run the lab

```sh
python3 runner/runner.py run labs/replicated-kv/lab.yaml --results-dir results
```

It takes about 40 s and prints a timestamped log. Expected end of the output:

```
[  10.15s] CUT: replica1 disconnected at 10.15 s
[  20.35s] RESTORED: replica1 reconnected at 20.35 s (primary applied 102, replica1 applied 51)
[  24.50s] replica1 caught up to 102 after 0.32 s
...
[  37.56s] cleanup done
```

The results file is `results/replicated-kv-<run_id>.json` (fields in DESIGN.md Section 6). Exit codes:
0 ok, 1 internal error, 2 lab file rejected, 3 service not healthy in time, 4 Docker missing or not running,
5 cut or restore command failed, 6 another run in progress or the project name is not owned by this runner,
7 results folder not writable, 8 the run finished but is not valid, 130 interrupted.

A run is *valid* only if the cut starts within 1 s of schedule, lasts the requested length +- 0.5 s, is restored, and every node starts empty; otherwise `status` is `invalid`, `valid` is false and `invalid_reasons` says why (`timing_out_of_tolerance`, `cut_not_restored`, `not_clean_start`, `applied_decreased`). The results file records `valid` for every run.

To change the failure, edit only `labs/replicated-kv/lab.yaml` (for example `duration_seconds: 5`).

## If something goes wrong

- Run the same command again: it removes leftovers first and replaces a stale lock automatically.
- By hand: `docker compose -p lab-replicated-kv down -v`, then delete `labs/replicated-kv/.runner.lock`
  only if the pid inside is not running.

## Tests

```sh
python3 -m unittest discover tests          # no Docker needed: loader and safety checks
python3 tests/integration.py T7 T4 T1       # needs Docker; any of T1..T13; T1_RUNS=1 for one repetition
sh ci/check.sh                              # what CI runs
```

Raw output of the runs reported in DESIGN.md is in `evidence/tests/` and `evidence/benchmark/`.

The tests that need a failure on demand use three test-only options of the runner (never for a real result):
`--test-cut-delay S` (cut S seconds late), `--test-skip-restore` (never restore the link), `--test-seed-leftover` (leave an old volume before the clean start).

## Benchmark and hand baseline

```sh
python3 scripts/benchmark.py 20 /tmp/my-bench      # 20 consecutive runs, about 14 minutes; without the 2nd argument it replaces evidence/benchmark/
python3 evidence/benchmark/analyze.py              # compare with the scripted baseline
```

The hand-operated baseline (3 to 5 runs typed by a person) is described in `evidence/baseline/procedure.md`; it has not been run, and its table is empty.

## What is built, reused, simulated, incomplete

| Part | Status |
|---|---|
| `runner/runner.py`: loader and safety checks, lock, environment manager, workload driver, fault injector, observer, results writer, interrupt handling | Built |
| Docker, Compose (`up --wait`, health checks, `down -v`), `docker network disconnect/connect`, PyYAML | Reused |
| `labs/replicated-kv/node.py`: the key-value service the lab runs | Simulated (my own simplified replicated log, not student code) |
| Hand-operated baseline (procedure and empty table ready, not run); Windows and Linux runs, student use, repeated-trial mode, second failure type, second lab | Incomplete or deferred |
| Hosted CI run | Ran once on Linux for the Assignment 5 revision: 19 of 20 checks passed (see DESIGN.md Sections 9 and 10, F-2) |
