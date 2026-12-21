# Core-workflow demo: recovering a lost event

A small, working version of the core workflow in [DESIGN.md](../../DESIGN.md), generated with an AI coding tool (Claude) using that document as the specification:

**a student request is accepted → saved → sent through a queue → analyzed by a separate worker → shown on the instructor dashboard, and if its queue message is lost, the reconciler finds it in the database and sends it again.**

## Run it

Needs only Python 3.10 or later; nothing to install.

```bash
cd finals/src
python run_demo.py          # Windows: py run_demo.py   (Ctrl+C stops everything)
```

Open the dashboard: <http://127.0.0.1:8080/?token=instructor-token>

In a second terminal, from the same folder:

```bash
python send.py samples/normal.json          # 1. normal operation
python send.py samples/normal.json          # 2. the same requests again (retries)
python send.py samples/lost_message.json    # 3. G003's queue message is lost
```

## Example inputs and expected outcomes

| Input | Expected outcome |
|---|---|
| `samples/normal.json`: student S1 asks for a full solution at 10:00, 10:04, 10:08 | 3 × HTTP 202; dashboard shows 3 analyzed and 1 review flag for S1 |
| `samples/normal.json` again | 3 × HTTP 200 (`already_accepted`); nothing new is stored or flagged |
| `samples/lost_message.json`: G-S1 sends G001, G002, G003; G-S2 asks a question; G003's message is lost | 4 × HTTP 202. At first G003 shows `pending analysis` and G-S1 is **not** flagged, with no error anywhere. About 30–40 s later the reconciler logs `RESENT G003`, G003 becomes `analyzed` (re-sends = 1), and G-S1 is flagged |

## What is in scope

| Part | File | Design section |
|---|---|---|
| Intake: `POST /events`, validation, event + outbox saved in one transaction, 202 / 200 / 409 / 400 / 401 / 413 | `intake.py` | 5, 7 (`ACCEPT_EVENT`) |
| Outbox publisher (every 1 s) and reconciler (every 10 s, threshold 30 s, at most 5 re-sends, then `stuck`) | `intake.py` | 7 (`PUBLISH_OUTBOX`, `RECONCILE`) |
| Worker: duplicate guard, two-sided rule R1, at most one flag, acknowledge after saving | `worker.py` | 7 (`PROCESS_MESSAGE`) |
| Dashboard: status of every event, re-send counts, review flags | `dashboard.py` | 4 |
| Saved state: the four tables of Section 6 | `store.py` | 6 |
| Sender with sample inputs | `send.py`, `samples/` | 2 (fixtures F-A and F-J's G003) |

**Out of scope:** real students, an AI tutor, authentication beyond fixed test tokens, rate limiting, several machines, and Docker.

## Differences from DESIGN.md

- **Stores:** DESIGN.md uses PostgreSQL and RabbitMQ. This demo keeps the same tables and keys in one SQLite file, and replaces RabbitMQ with a small `queue` table that follows the same rules (one worker at a time, removed only on acknowledgement, handed out again after a worker restart). That lets it run on any computer with only Python.
- **Lost message:** simulated. The sample file lists G003 under `lose`, so the worker acknowledges its first message without processing it, the same fault injection as `DROP_IDS` in the full prototype.
- **Three programs on one computer:** intake, worker, and dashboard are separate processes, as in the design, but not separate containers.
