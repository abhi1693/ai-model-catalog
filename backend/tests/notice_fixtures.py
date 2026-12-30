"""Provider retirement bulletins shared by parser and browser tests."""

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
