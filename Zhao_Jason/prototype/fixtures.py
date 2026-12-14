"""Test fixtures from Section 2 of DESIGN.md (all events fictional; times on 2026-01-15 UTC)."""

from datetime import datetime, timedelta, timezone

BASE = datetime(2026, 1, 15, 10, 0, 0, tzinfo=timezone.utc)


def event(eid, student, t, etype="full_solution_request", text="Write the whole function for me"):
    return {"event_id": eid, "student_id": student, "session_id": "sess-1",
            "occurred_at": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "event_type": etype, "text": text}


# F-A: S1 sends three full-solution requests within 8 minutes -> 1 flag.
F_A = [event("E1", "S1", BASE), event("E2", "S1", BASE + timedelta(minutes=4)),
       event("E3", "S1", BASE + timedelta(minutes=8))]


# F-B to F-E (rule R1 boundaries) and the crash fixtures F-H and F-I.
def _at(*secs):
    return [BASE + timedelta(seconds=x) for x in secs]


F_B = [event(e, "S2", t) for e, t in zip(["E4", "E5", "E6"], _at(0, 300, 660))]          # 660 s: no flag
F_C = [event(f"E{n}", "S3", t, "question", "Can you explain this loop?")
       for n, t in zip(range(7, 12), _at(0, 120, 240, 360, 480))]                          # questions: no flag
F_D = [event(e, "S4", t) for e, t in zip(["E12", "E13", "E14"], _at(0, 300, 600))]        # exactly 600 s: flag
F_E = [event(e, "S5", t) for e, t in zip(["E15", "E16", "E18"], _at(0, 300, 601))]        # 601 s: no flag
EXPECTED_FLAGS_FA_FE = ["S1", "S4"]
F_H = [event(e, "S6", t) for e, t in zip(["E19", "E20", "E17"], _at(0, 240, 480))]        # crash on E17
F_I = [event(e, "S7", t) for e, t in zip(["E21", "E22"], _at(0, 240))]                    # crash on E22


def f_g():
    """F-G: 20 students x 5 events = 100. G-S1..G-S5 each send 3 full-solution requests
    4 minutes apart plus 2 questions (5 flags expected); the other 15 send only questions."""
    events, n = [], 0
    for s in range(1, 21):
        for k in range(5):
            n += 1
            if s <= 5 and k < 3:
                events.append(event(f"G{n:03d}", f"G-S{s}", BASE + timedelta(minutes=4 * k)))
            else:
                events.append(event(f"G{n:03d}", f"G-S{s}", BASE + timedelta(minutes=15 + k),
                                    "question", "Can you explain this loop?"))
    return events


F_G = f_g()
EXPECTED_FLAGS_FG = ["G-S1", "G-S2", "G-S3", "G-S4", "G-S5"]

# F-J: F-G with 10 lost messages, including the flag-triggering third request of
# G-S1 (G003) and G-S2 (G008). Same IDs as experiment E2.
LOST_FJ = ["G003", "G008", "G012", "G027", "G033", "G041", "G056", "G064", "G079", "G095"]
