# Hand-operated baseline (3 to 5 runs by a person)

**Status: NOT RUN. No hand-run numbers exist yet; the table in [manual-runs.csv](manual-runs.csv) is empty.**

Same lab, workload and failure as the runner; only the operator differs. Use a stopwatch (a phone is fine). Run from the `5/` folder with Docker running.
`P` below is `lab-replicated-kv`.

1. Terminal A, clean start and start the services:
   `docker compose -p P -f labs/replicated-kv/compose.yaml down -v`
   `docker compose -p P -f labs/replicated-kv/compose.yaml up -d --wait`
2. Terminal B, prepare these two commands without pressing Enter:
   - Cut: `docker network disconnect P_default P-replica1-1`
   - Read and restore: `docker exec P-primary-1 wget -qO- http://127.0.0.1:8080/; docker exec P-replica1-1 wget -qO- http://127.0.0.1:8080/; docker network connect P_default P-replica1-1`
3. Terminal A: `python3 scripts/baseline_writer.py`. Start the stopwatch when it prints "writing now".
4. At 10 s press Enter on the cut command. Write down the stopwatch time.
5. At 20 s (10 s after the cut) run the read-and-restore line. Write down the time. Missing count = primary value minus replica1 value from the two lines it prints.
6. When the writer prints "done", read the three counts: `docker exec P-primary-1 wget -qO- http://127.0.0.1:8080/` (and the same for `P-replica1-1` and `P-replica2-1`). Did replica1 catch up (y/n)?
7. Terminal A: `docker compose -p P -f labs/replicated-kv/compose.yaml down -v`
8. Add one row to `manual-runs.csv`: cut start, cut length, missing count, whether replica1 caught up, total minutes, mistakes.

To compare: report lowest, median and highest of the cut start, cut length and missing count next to [../benchmark/summary.txt](../benchmark/summary.txt). With 3 to 5 runs by one person who knows the system this is a rough reference, not a measure of students.
