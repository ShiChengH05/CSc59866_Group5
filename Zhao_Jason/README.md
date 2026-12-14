# Lost-Event Recovery Prototype: run instructions

This folder holds the working prototype for my design in [DESIGN.md](DESIGN.md). A fictional student request is accepted by an intake service, saved in PostgreSQL, sent through RabbitMQ to an analysis worker that applies flag rule R1, and shown on an instructor dashboard. A reconciler re-sends any saved request that was never analyzed, so a lost message is recovered.

This is a **local demonstration**, not a production campus service. All data is fictional, the access tokens are fixed test values, and there is no real student authentication.

## What is built, reused, simulated, and incomplete

| Part | Status | File |
|---|---|---|
| Intake API (`POST /events`), outbox publisher, reconciler | **Implemented** | `prototype/intake.py` |
| Analysis worker (rule R1, duplicate-safe, bounded retries for failing events) | **Implemented** | `prototype/worker.py` |
| Dashboard (read only) | **Implemented** | `prototype/dashboard.py` |
| Database tables (DESIGN.md Section 6) | **Implemented** | `prototype/schema.sql` |
| Single-application baseline A (for comparison only) | **Implemented** | `prototype/baseline_a.py` |
| Docker image and five-container Compose file | **Implemented**, verified in CI | `prototype/Dockerfile`, `compose.yaml` |
| Tests T1–T11 and the queue-only baseline (15 tests) | **Implemented** | `prototype/tests/` |
| Benchmarks: worker running vs stopped; design B vs baseline A | **Implemented** | `prototype/bench.py`, `prototype/bench_t7.py` |
| PostgreSQL 16, RabbitMQ 3.12/3.13, FastAPI, psycopg, pika | **Reused** | `prototype/requirements.txt` |
| Students and their requests | **Simulated** | `prototype/fixtures.py` |
| Lost messages, crashes, failing events, heavy analysis | **Simulated** with test settings (`DROP_IDS`, `CRASH_AFTER_COMMIT`, `FAIL_IDS`, `ANALYSIS_CPU_MS`) | `prototype/worker.py`, `prototype/common.py` |
| Running Docker on my development machine | **Blocked**: images cannot be downloaded there, so Compose runs only in CI | — |
| Rate limiting, per-student authentication | **Deferred** to Semester II | — |
| LLM tutor and analyzer, code evaluation | **Deferred** to Semester II | — |

## Option A: run everything with Docker Compose

Needs Docker with Compose v2. From this folder:

```bash
docker compose up -d --build --wait      # five containers; the first start also creates the tables
```

Then send an event and open the dashboard as in step 4 below. Useful commands:

```bash
docker compose stop worker               # analysis down: intake keeps accepting, events wait
docker compose start worker              # waiting events are analyzed
docker compose logs -f intake worker     # one line per action (ACCEPTED, PUBLISHED, RESENT, ACK ...)
docker compose down                      # stop; data volumes are kept
docker compose down -v                   # stop and delete all data
```

The CI job `compose-smoke` runs these steps on every push ([`compose_smoke.py`](prototype/compose_smoke.py)). I could not run them on my own machine (see the table above).

## Option B: run the programs directly

### 1. Prerequisites

- Python 3.11 or later
- PostgreSQL 16 and RabbitMQ 3.12 or later, running locally, either installed directly or as two containers:

```bash
docker run -d --name lost-events-pg -e POSTGRES_PASSWORD=postgres -p 5432:5432 postgres:16
docker run -d --name lost-events-mq -p 5672:5672 rabbitmq:3.13
```

### 2. Install

```bash
cd prototype    # run from the folder that contains this README
python -m pip install -r requirements.txt
```

### 3. Configure

Every program reads these environment variables. The values shown are the defaults.

```bash
export DATABASE_URL="postgresql://postgres:postgres@127.0.0.1:5432/postgres"
export RABBITMQ_URL="amqp://guest:guest@127.0.0.1:5672/%2F"
```

On Windows PowerShell use `$env:DATABASE_URL="..."` instead of `export`.

| Setting | Default | Used by | Meaning |
|---|---|---|---|
| `SWEEP_INTERVAL_S` | 10 | intake | Seconds between reconciler sweeps |
| `SWEEP_THRESHOLD_S` | 30 | intake | Re-send events last sent more than this many seconds ago |
| `RECONCILER_ENABLED` | 1 | intake | `0` turns the reconciler off (queue-only baseline) |
| `POOL_TIMEOUT_S` | 5 | intake | Seconds to wait for the database before answering 503 |
| `DROP_IDS`, `CRASH_AFTER_COMMIT`, `FAIL_IDS` | empty | worker | Test-only fault injection (see `worker.py`) |

### 4. Run the system by hand

```bash
python -c "import stack; stack.reset_state()"          # create tables, empty the queue (deletes data)
uvicorn intake:app --port 8000                          # terminal 1
python worker.py                                        # terminal 2
uvicorn dashboard:app --port 8080                       # terminal 3
```

Send one event, the same as G003 in DESIGN.md:

```bash
curl -i -X POST http://127.0.0.1:8000/events -H "X-Sender-Token: test-token" \
  -d '{"event_id":"G003","student_id":"G-S1","session_id":"sess-1","occurred_at":"2026-01-15T10:08:00Z","event_type":"full_solution_request","text":"Write the whole function for me"}'
```

Expected: `HTTP/1.1 202 Accepted`. Sending the same command again returns `200 OK` with the same body.

Open the dashboard at <http://127.0.0.1:8080/dashboard?token=instructor-token>.

To see a lost message recovered, restart the worker with `DROP_IDS=G003 python worker.py` before sending G003. The dashboard shows G003 as `pending analysis` until the reconciler re-sends it about 30–40 seconds later.

To run baseline A instead of the three programs: `uvicorn baseline_a:app --port 8000` (it also serves `/dashboard`).

### 5. Run the tests

```bash
python -m pytest -v tests
```

The tests start and stop the programs themselves. They need PostgreSQL and RabbitMQ running and ports 8000, 8009, and 8080 free. They take about 3.5 minutes. Each test writes a JSON evidence file to `../evidence/` and program logs to `logs/` (set `LOG_DIR` to change it).

| Test file | Tests |
|---|---|
| `test_normal.py` | T1 normal operation, T3 retry after a lost reply |
| `test_rule_and_validation.py` | T2 and T8 at unit level (rule R1 boundaries, input validation) |
| `test_two_workers.py` | T2 on the running system with two workers |
| `test_outage.py` | T4 worker outage |
| `test_crash.py` | T5 crash after commit, before acknowledgement (F-H and F-I) |
| `test_reconciliation_100.py` | T6 100 events with worker stops and an intake kill |
| `test_input_and_access.py` | T8 invalid input, wrong token, database unreachable; T9 flag wording and dashboard access |
| `test_lost_messages.py` | T10 lost messages recovered, and the queue-only baseline |
| `test_poison.py` | T11 an event whose analysis always fails is marked `stuck` |

To make T10 faster, set `T10_SWEEP_INTERVAL_S=2 T10_SWEEP_THRESHOLD_S=5`.

### 6. Run the benchmarks

```bash
python bench.py        # design B with the worker running vs stopped; about 1 minute
python bench_t7.py     # design B vs baseline A, normal / heavy analysis / analysis crash; about 5 minutes
```

They write `../evidence/benchmark_summary.json`, `../evidence/t7_summary.json`, and one CSV row per request.

## Continuous integration

The workflow [`.github/workflows/lost-events-ci.yml`](../.github/workflows/lost-events-ci.yml) runs on every push that changes this folder. It has two jobs:

- **tests**: starts PostgreSQL 16 and RabbitMQ 3.13 as service containers, installs the requirements, runs all 15 tests, and uploads the evidence files as the artifact `ci-evidence`.
- **compose-smoke**: builds the image, starts the five containers with Docker Compose, checks the normal path, a stopped worker, and that data survives `docker compose down` and `up`, and uploads `compose-evidence`.

Results are on the repository's **Actions** tab.

## Troubleshooting

| Problem | Likely cause | Fix |
|---|---|---|
| `connection refused` on port 5432 or 5672 | PostgreSQL or RabbitMQ not running | Start them (step 1) and check `DATABASE_URL` and `RABBITMQ_URL` |
| `address already in use` | Something already on port 8000 or 8080 | Stop it, or set `INTAKE_PORT` and `DASHBOARD_PORT` |
| `POST /events` returns 503 | Database unreachable | Start PostgreSQL; senders retry with the same `event_id` |
| Events stay `pending analysis` | Worker not running, or reconciler off | Start `worker.py`; check `RECONCILER_ENABLED` is not `0` |
| An event shows `stuck` | Its analysis failed 6 times (first delivery and 5 re-sends) | Read the worker log for `REJECTED <id>`; fix the cause, then reset it (DESIGN.md Section 11) |
| `401` from `/events` | Missing sender token | Send header `X-Sender-Token: test-token` |
