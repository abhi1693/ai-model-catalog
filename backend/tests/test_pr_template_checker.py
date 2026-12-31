"""Exercise PR submission validation with complete, realistic bodies."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".github/scripts/check-pr-template.py"
VALID_BODY = """## Why

Clarify the submission format.

## What changed

Validate every verification row.

## Verification

| Check or scenario | Result |
| --- | --- |
| Unit test | Passed |

## Impact and rollout

- **API or generated client:** None
- **Snapshots or corrections:** None
- **Configuration, secrets, or deployment:** None
- **Compatibility and rollback:** None

## Review checklist

- [x] Tests cover the changed behavior, or I explained why they are unnecessary.
- [x] I regenerated the OpenAPI contract and frontend client if I changed API models.
- [x] I updated documentation and configuration examples where needed.
- [x] The diff contains no credentials, downloaded snapshots, or build artifacts.
"""


def test_pr_template_rejects_malformed_verification_row(tmp_path: Path) -> None:
    body = tmp_path / "pr.md"
    body.write_text(
        VALID_BODY.replace(
            "| Unit test | Passed |",
            "| Unit test | Passed | unexpected cell |\n| Build | Passed |",
        )
    )

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--body-file", str(body)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "verification" in result.stdout.lower()


def test_pr_template_accepts_complete_verification_table(tmp_path: Path) -> None:
    body = tmp_path / "pr.md"
    body.write_text(VALID_BODY)

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--body-file", str(body)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0


def test_pr_template_rejects_symlink_outside_working_directory(tmp_path: Path) -> None:
    work = tmp_path / "review"
    work.mkdir()
    outside = tmp_path / "pr.md"
    outside.write_text(VALID_BODY)
    (work / "proposal.md").symlink_to(outside)
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--body-file", "proposal.md"],
        cwd=work,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "working directory" in result.stderr


@pytest.mark.parametrize(
    ("body", "draft", "code"), [(VALID_BODY, False, 0), ("", False, 1), (None, True, 0)]
)
def test_pr_event_uses_workflow_input(body: str | None, draft: bool, code: int) -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--event"],
        input=json.dumps({"pull_request": {"draft": draft, "body": body}}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == code, result.stderr
