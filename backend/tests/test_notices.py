from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from catalog.api import application as api
from catalog.sources.notices.anthropic import parse as claude_notices
from catalog.sources.notices.gemini import parse as gemini_notices

CLAUDE = """
## Model status
| API model name | Current state | Deprecated | Tentative retirement date |
| --- | --- | --- | --- |
| claude-current | Active | N/A | Not sooner than June 14, 2027 |
| claude-preview | Deprecated | May 5, 2025 | To be announced |
| claude-old | Retired | May 6, 2025 | August 1, 2025 |
| claude-older | Deprecated | May 5, 2025 | May 5, 2028 |

## Deprecation history
### 2025-05-06: Older models
| Retirement date | Deprecated model | Recommended replacement |
| August 1, 2025 | `claude-old` | `claude-next` or `claude-current` |
## API parameter deprecations
| June 1, 2025 | `temperature` | `other` |
"""

GOOGLE = """
## Models
<table><thead><tr><th>Model</th><th>Release date</th><th>Shutdown date</th>
<th>Recommended replacement</th></tr></thead><tbody>
<tr><th>`gemini-old`</th><th>March 8, 2024</th><th>June 6, 2028</th><th>`gemini-next` or `gemini-latest`</th></tr>
<tr><td>`gemini-current`</td><td></td><td>No shutdown date announced</td><td>`gemini-latest`</td></tr>
<tr><td>`gemini-alias`</td><td></td><td>N/A</td><td>`gemini-next` (`gemini-alias` automatically routes to `other`.)</td></tr>
<tr><td>`gemini-routed`</td><td></td><td>March 5, 2026</td><td>`gemini-next` (the endpoint automatically routes API requests)</td></tr>
<tr><td>`gemini-music`</td><td></td><td>June 6, 2028</td><td>None (try other `apps`)</td></tr>
</tbody></table>
<table><tr><th>Agent</th><th>Release date</th><th>Shutdown date</th><th>Recommended replacement</th></tr>
<tr><td>`agent`</td><td></td><td>June 6, 2028</td><td>`next`</td></tr></table>
"""


def test_claude_confirms_dates_and_replacements_from_retirement_history():
    results = claude_notices(CLAUDE)
    assert set(results) == {"claude-old", "claude-preview", "claude-older"}
    assert results["claude-old"].status == "retired"
    assert results["claude-old"].retirement == date(2025, 8, 1)
    assert results["claude-old"].replacements == ["claude-next", "claude-current"]
    assert results["claude-preview"].retirement is None
    assert results["claude-older"].retirement is None


def test_gemini_does_not_mistake_redirects_or_general_recommendations_for_retirements():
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
    monkeypatch, tmp_path
):
    def handle(request):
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

    monkeypatch.setattr(api, "DATA", tmp_path)
    monkeypatch.setattr(api, "transport", httpx.MockTransport(handle))
    with TestClient(api.app) as client:
        rows = client.get("/v1/deprecations.json").json()["models"]
        assert [(m["provider"], m["upstream_id"], m["status"]) for m in rows] == [
            ("anthropic", "claude-old", "retired"),
            ("gemini", "gemini-old", "deprecated"),
        ]
        assert rows[0]["notice_source"].endswith("/model-deprecations")
        assert rows[1]["replacements"] == ["gemini-next", "gemini-latest"]
    monkeypatch.setattr(
        api,
        "transport",
        httpx.MockTransport(lambda req: httpx.Response(200, text="unexpected")),
    )
    with TestClient(api.app) as client:
        data = client.get("/v1/deprecations.json").json()
        assert data["models"] == rows and all(s["stale"] for s in data["sources"])


@pytest.mark.parametrize("collector", [claude_notices, gemini_notices])
def test_invalid_notice_formats_do_not_replace_verified_snapshots(collector):
    with pytest.raises(ValueError):
        collector("# Notices\nNot available")
