import json
import os
import pathlib
import subprocess
import sys
from datetime import datetime, timezone

import pytest

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

EVIDENCE_DIR = pathlib.Path(os.environ.get("EVIDENCE_DIR", HERE.parent / "evidence"))


def git_revision() -> str:
    """Short commit ID; '+local-changes' if the working copy differs from that commit."""
    try:
        run = lambda *a: subprocess.run(["git", *a], cwd=HERE, capture_output=True, text=True, timeout=5).stdout.strip()
        rev = run("rev-parse", "--short", "HEAD") or "uncommitted"
        return rev + ("+local-changes" if run("status", "--porcelain", ".") else "")
    except Exception:
        return "uncommitted"


@pytest.fixture
def record():
    """Write a JSON evidence file for one test."""
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

    def _record(name: str, data: dict):
        data = {"test": name, "recorded_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "code_revision": os.environ.get("GITHUB_SHA", "")[:12] or git_revision(), **data}
        (EVIDENCE_DIR / f"{name}.json").write_text(json.dumps(data, indent=2, default=str))
    return _record
