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
def test_task_submission(tmp_path: Path, body: str, error: str | None) -> None:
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
        cwd=tmp_path,
        capture_output=True,
        check=False,
        text=True,
    )
    if error:
        assert result.returncode == 1
        assert error in result.stdout
    else:
        assert result.returncode == 0, result.stdout


def test_issue_template_rejects_sibling_input(tmp_path: Path) -> None:
    work = tmp_path / "draft"
    work.mkdir()
    other = tmp_path / "drafts"
    other.mkdir()
    (other / "task.md").write_text(TASK)
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--form",
            "task",
            "--title",
            "task: Keep prior prices",
            "--body-file",
            "../drafts/task.md",
        ],
        cwd=work,
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 2
    assert "working directory" in result.stderr
