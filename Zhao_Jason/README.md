# Lost-Event Recovery Prototype: run instructions

This folder holds the working prototype for my design in [DESIGN.md](DESIGN.md). A fictional student request is accepted by an intake service, saved in PostgreSQL, sent through RabbitMQ to an analysis worker that applies flag rule R1, and shown on an instructor dashboard. A reconciler re-sends any saved request that was never analyzed, so a lost message is recovered.

All data is fictional. No real student data is used.

## What is built, reused, simulated, and incomplete

| Part | Status | File |
|---|---|---|
| Intake API (`POST /events`), outbox publisher, reconciler | **Built** | `prototype/intake.py` |
| Analysis worker (rule R1, duplicate-safe) | **Built** | `prototype/worker.py` |
| Dashboard (read only) | **Built** | `prototype/dashboard.py` |
| Database tables (Section 6) | **Built** | `prototype/schema.sql` |
| Tests T1, T2, T3, T10 and the queue-only baseline | **Built** | `prototype/tests/` |
| Benchmark (response time with worker running vs stopped) | **Built** | `prototype/bench.py` |
| PostgreSQL 16, RabbitMQ 3.12/3.13, FastAPI, psycopg, pika | **Reused** | `prototype/requirements.txt` |
| Students and their requests | **Simulated** | `prototype/fixtures.py` |
| Lost messages | **Simulated** with the worker's `DROP_IDS` test setting | `prototype/worker.py` |
| Docker Compose file for all five containers | **Incomplete** (not written yet) | — |
| Dead-letter queue, rate limiting, single-application baseline A, tests T4–T9 beyond T8's validation unit test | **Incomplete** | — |
| LLM tutor and analyzer, code evaluation, real authentication | **Deferred** to Semester II | — |

## 1. Prerequisites

- Python 3.11 or later
- PostgreSQL 16 and RabbitMQ 3.12 or later, running locally. The easiest way is Docker:

```bash
docker run -d --name lost-events-pg -e POSTGRES_PASSWORD=postgres -p 5432:5432 postgres:16
docker run -d --name lost-events-mq -p 5672:5672 rabbitmq:3.13
```

The Docker commands use the same images as the CI workflow. They were not run on my development machine, where PostgreSQL and RabbitMQ were installed directly instead.

## 2. Install

```bash
cd prototype    # run from the folder that contains this README
python -m pip install -r requirements.txt
```

## 3. Configure

Every program reads these environment variables. The values shown are the defaults for the Docker setup above.

```bash
export DATABASE_URL="postgresql://postgres:postgres@127.0.0.1:5432/postgres"
export RABBITMQ_URL="amqp://guest:guest@127.0.0.1:5672/%2F"
```

On Windows PowerShell use `$env:DATABASE_URL="..."` instead of `export`.

## 4. Run the system by hand

```bash
python -c "import stack; stack.reset_state()"          # create tables, empty the queue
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

## 5. Run the tests

```bash
python -m pytest -v tests
```

The tests start and stop the three programs themselves. They need PostgreSQL and RabbitMQ running and ports 8000 and 8080 free. They take about 2 minutes. Each test writes a JSON evidence file to `../evidence/`.

To make T10 faster, set `T10_SWEEP_INTERVAL_S=2 T10_SWEEP_THRESHOLD_S=5`.

## 6. Run the benchmark

```bash
python bench.py
```

This writes `../evidence/benchmark_requests.csv` (one row per request) and `../evidence/benchmark_summary.json`. It takes about 1 minute.

## 7. Continuous integration

The workflow [`.github/workflows/lost-events-ci.yml`](../.github/workflows/lost-events-ci.yml) runs on every push that changes this project folder. It starts PostgreSQL 16 and RabbitMQ 3.13 as service containers, installs the requirements, runs the tests, and uploads the evidence files as an artifact named `ci-evidence`. Results are on the repository's **Actions** tab.

## Troubleshooting

| Problem | Likely cause | Fix |
|---|---|---|
| `connection refused` on port 5432 or 5672 | PostgreSQL or RabbitMQ not running | Start them (step 1) and check `DATABASE_URL` and `RABBITMQ_URL` |
| `address already in use` | Something already on port 8000 or 8080 | Stop it, or set `INTAKE_PORT` and `DASHBOARD_PORT` |
| Events stay `pending analysis` | Worker not running, or reconciler off | Start `worker.py`; check `RECONCILER_ENABLED` is not `0` |
| `401` from `/events` | Missing sender token | Send header `X-Sender-Token: test-token` |
