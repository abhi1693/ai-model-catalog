from collections.abc import Callable
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from catalog.api import application as api
from catalog.schemas.snapshots import Notice
from catalog.sources.notices.anthropic import parse as claude_notices
from catalog.sources.notices.gemini import parse as gemini_notices
from tests import startup
from tests.notice_fixtures import CLAUDE, GOOGLE


def test_claude_confirms_dates_and_replacements_from_retirement_history() -> None:
    results = claude_notices(CLAUDE)
    assert set(results) == {"claude-old", "claude-preview", "claude-older"}
    assert results["claude-old"].status == "retired"
    assert results["claude-old"].retirement == date(2025, 8, 1)
    assert results["claude-old"].replacements == ["claude-next", "claude-current"]
    assert results["claude-preview"].retirement is None
    assert results["claude-older"].retirement is None


def test_claude_retirement_only_includes_the_alias_explicitly_named_for_that_id() -> (
    None
):
    alias, pinned = "claude-opus-4-5", "claude-opus-4-5-20251101"
    table = CLAUDE.replace("claude-old`", pinned + "`").replace(
        "| claude-old | Retired", f"| {pinned} | Deprecated"
    )
    note = f"This retirement includes `{alias}`, the same model’s ID without a date."
    explicit = table.replace("## API parameter", f"\n{note}\n## API parameter")
    notices = claude_notices(explicit)
    assert notices[alias] == notices[pinned]
    assert notices[alias].retirement == date(2025, 8, 1)
    assert notices[alias].replacements == ["claude-next", "claude-current"]
    assert alias not in claude_notices(table)
    assert alias not in claude_notices(
        explicit.replace(pinned, "claude-other-20251101")
    )
    assert alias not in claude_notices(
        explicit.replace(note, "### Another model\n" + note)
    )


def test_gemini_redirects_and_recommendations_do_not_imply_retirement() -> None:
    results = gemini_notices(GOOGLE)
    assert set(results) == {
        "gemini-old",
        "gemini-alias",
        "gemini-routed",
        "gemini-music",
    }
    assert results["gemini-old"].retirement == date(2028, 6, 6)
    assert results["gemini-old"].replacements == ["gemini-next", "gemini-latest"]
    for key in ("gemini-alias", "gemini-routed"):
        assert results[key].retirement is None
        assert results[key].replacements == ["gemini-next"]
    assert results["gemini-music"].replacements == []


def test_global_notices_are_scoped_by_host_and_survive_bad_upstream_tables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "models.dev" and request.url.path == "/api.json":
            return httpx.Response(
                200,
                json={
                    p: {
                        "name": p,
                        "models": {
                            key: {"id": key, "name": key}
                            for key in ("gemini-old", "claude-old")
                        },
                    }
                    for p in ("anthropic", "google", "third-party")
                },
            )
        if request.url.host == "platform.claude.com":
            return httpx.Response(200, text=CLAUDE)
        if request.url.host == "aistudio.google.com":
            return httpx.Response(200, text=GOOGLE)
        return httpx.Response(503)

    monkeypatch.setattr(startup, "transport", httpx.MockTransport(handle))
    with TestClient(api.app) as client:
        startup.publish(client)
        rows = client.get("/v1/deprecations.json").json()["models"]
        assert [(m["provider"], m["upstream_id"], m["status"]) for m in rows] == [
            ("anthropic", "claude-old", "retired"),
            ("gemini", "gemini-old", "deprecated"),
        ]
        assert rows[0]["notice_source"].endswith("/model-deprecations")
        assert rows[1]["replacements"] == ["gemini-next", "gemini-latest"]
    monkeypatch.setattr(
        startup,
        "transport",
        httpx.MockTransport(lambda req: httpx.Response(200, text="unexpected")),
    )
    with TestClient(api.app) as client:
        startup.publish(client)
        data = client.get("/v1/deprecations.json").json()
        assert data["models"] == rows and all(s["stale"] for s in data["sources"])


@pytest.mark.parametrize("collector", [claude_notices, gemini_notices])
def test_invalid_notice_formats_do_not_replace_verified_snapshots(
    collector: Callable[[str], dict[str, Notice]],
) -> None:
    with pytest.raises(ValueError):
        collector("# Notices\nNot available")
