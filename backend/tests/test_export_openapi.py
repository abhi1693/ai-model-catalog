"""Exercise the generated contracts in an isolated output directory."""

import json
import sys
from pathlib import Path

import pytest

import export_openapi


def test_browser_tools_share_the_api_terms_and_detect_stale_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(export_openapi, "FRONTEND", tmp_path)
    monkeypatch.setattr(sys, "argv", ["export_openapi.py"])
    target = tmp_path / "src/api/tools.json"
    target.parent.mkdir(parents=True)
    export_openapi.main()

    spec = json.loads((tmp_path / "openapi.json").read_text())
    terms = spec["info"]["termsOfService"]
    tools = json.loads(target.read_text())
    assert tools
    for tool in tools.values():
        assert tool["description"].endswith(f"paid agreement ({terms}).")

    monkeypatch.setattr(sys, "argv", ["export_openapi.py", "--check"])
    export_openapi.main()
    target.write_text("{}")
    with pytest.raises(SystemExit, match="Outdated .*tools.json"):
        export_openapi.main()
    assert target.read_text() == "{}"
