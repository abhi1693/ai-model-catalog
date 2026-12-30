"""Exercise the contributor CLI with a real maintenance submission."""

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".github/scripts/check-issue-template.py"
TASK = """### Goal
Keep the last verified prices during an outage.

### Scope
Catalog refresh

### Acceptance criteria
The API serves prior prices with a stale source marker.

### Verification
Simulate a timeout after a successful refresh.
"""


@pytest.mark.parametrize(
    ("body", "error"),
    [
        (TASK, None),
        (TASK.replace("Catalog refresh", "_No response_"), "Fill in 'Scope'"),
        (TASK.replace("### Goal", "### Summary"), "field labels and order"),
    ],
)
def test_task_submission(tmp_path, body, error):
    path = tmp_path / "task.md"
    path.write_text(body)
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--form",
            "task",
            "--title",
            "task: Keep prior prices",
            "--body-file",
            str(path),
        ],
        capture_output=True,
        check=False,
        text=True,
    )
    if error:
        assert result.returncode == 1
        assert error in result.stdout
    else:
        assert result.returncode == 0, result.stdout
