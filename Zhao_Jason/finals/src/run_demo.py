"""Start the whole demo: intake, worker, and dashboard, as three separate programs.

    python run_demo.py          (Ctrl+C stops everything)

It starts from an empty database each time and prints every program's log lines, labeled.
"""
import subprocess
import sys
import threading
import time

import config
import store

PROGRAMS = [("intake   ", "intake.py"), ("worker   ", "worker.py"), ("dashboard", "dashboard.py")]


def relay(label, proc):
    for line in proc.stdout:
        print(f"[{label}] {line.rstrip()}", flush=True)


def main():
    store.init_db(reset=True)
    print("Starting from an empty database.\n")
    procs = []
    for label, script in PROGRAMS:
        p = subprocess.Popen([sys.executable, "-u", script], cwd=config.HERE, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True)
        threading.Thread(target=relay, args=(label, p), daemon=True).start()
        procs.append(p)
        time.sleep(0.5)
    print(f"\nDashboard: http://127.0.0.1:{config.DASHBOARD_PORT}/?token={config.INSTRUCTOR_TOKEN}")
    print("In a second terminal:  python send.py samples/normal.json\n")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
        print("A program stopped unexpectedly; stopping the demo.")
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            p.terminate()


if __name__ == "__main__":
    main()
