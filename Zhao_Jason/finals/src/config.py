"""Settings for the core-workflow demo. Values match DESIGN.md (Sections 2, 5, and 7)."""
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("DEMO_DB", HERE / "data" / "demo.db"))

INTAKE_PORT = int(os.environ.get("INTAKE_PORT", "8000"))
DASHBOARD_PORT = int(os.environ.get("DASHBOARD_PORT", "8080"))
SENDER_TOKEN = "test-token"            # sender -> intake (X-Sender-Token)
INSTRUCTOR_TOKEN = "instructor-token"  # instructor -> dashboard (?token=)

# Rule R1: 3 or more full-solution requests by one student in one session within 600 s.
WINDOW_SECONDS = 600
THRESHOLD = 3
REASON = ("Review suggested. This is not a finding of misconduct. "
          "Rule R1: 3 or more full-solution requests within 600 seconds.")
TUTOR_REPLY = "Try tracing the loop by hand first."

# Input limits (Section 5).
MAX_BODY_BYTES = 4096
MAX_TEXT_CHARS = 2000
FUTURE_LIMIT_SECONDS = 300
EVENT_TYPES = {"question", "full_solution_request", "hint_request"}

# Delivery and recovery (Section 7).
PUBLISH_INTERVAL_S = float(os.environ.get("PUBLISH_INTERVAL_S", "1"))
SWEEP_INTERVAL_S = float(os.environ.get("SWEEP_INTERVAL_S", "10"))
SWEEP_THRESHOLD_S = float(os.environ.get("SWEEP_THRESHOLD_S", "30"))
RESEND_LIMIT = 5
