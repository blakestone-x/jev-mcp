"""Exercise the offline stdio demo against the scripted context trial."""

import json
import os
import subprocess
import sys
from pathlib import Path

PAIRED = Path(__file__).resolve().parents[1] / "examples" / "paired"


def test_offline_mcp_resume_matches_scripted_trial() -> None:
    # Keep process and temporary-directory settings, not provider credentials.
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "TMP", "TEMP", "TMPDIR") if key in os.environ}

    def run(script: str) -> bytes:
        result = subprocess.run(
            [sys.executable, "-B", PAIRED / script], env=env, capture_output=True, timeout=60,
        )
        assert (result.returncode, result.stderr) == (0, b"")
        return result.stdout

    expected = json.loads(run("context_trial_demo.py"))
    output = run("context_mcp_demo.py")
    assert json.loads(output) == {"before_stop": 3, "after_resume": 3, "trial": expected}
    for fragment in (b"Quiet.", b"Wind.", b"bell.", b"box.", b"weather station", b"ringing alarm", b"packages"):
        assert fragment not in output
