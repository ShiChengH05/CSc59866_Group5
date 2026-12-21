"""Sender: posts the events in a sample file to intake and prints each reply.

    python send.py samples/normal.json              normal operation
    python send.py samples/normal.json              (again) identical retries -> 200, nothing new
    python send.py samples/lost_message.json        G003's message is lost on purpose

A sample file may list "lose" IDs: their queue message is dropped once (demo fault injection),
as if lost on the network. Events are sent 2 seconds apart, like a student typing over time.
"""
import json
import sys
import time
import urllib.error
import urllib.request

import config
import store


def post(ev):
    req = urllib.request.Request(f"http://127.0.0.1:{config.INTAKE_PORT}/events", data=json.dumps(ev).encode(),
                                 headers={"X-Sender-Token": config.SENDER_TOKEN, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sample = json.load(open(sys.argv[1], encoding="utf-8"))
    print(f"Sample: {sample['description']}\nExpected: {sample['expected']}\n")
    if sample.get("lose"):
        conn = store.connect()
        for eid in sample["lose"]:
            conn.execute("INSERT OR IGNORE INTO test_drops VALUES (?)", (eid,))
        print(f"(demo) The queue message for {', '.join(sample['lose'])} will be lost once.\n")
    for i, ev in enumerate(sample["events"]):
        if i:
            time.sleep(sample.get("gap_seconds", 2))
        code, body = post(ev)
        print(f"  {ev['event_id']} {ev['student_id']} {ev['event_type']:<22} -> HTTP {code} {body.get('status', body.get('error'))}")


if __name__ == "__main__":
    main()
