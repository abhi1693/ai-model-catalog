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

MISTRAL = """
## Featured models
- [Feature](/models/other.md) (`unverified`)
## Generalist models
- [Example](/models/current.md) (v1 · `current`, `current-latest` · 2K context): Try `not-an-id`.
- [Local weights](/models/local.md) (v1): no hosted API
## OCR models
- [Document](/models/doc.md) (`mistral-ocr-test`): extractor
## Audio models
- [Transcribe](/models/transcribe.md) (`voxtral-mini-transcribe-3`): Speech
- [Synthesize](/models/speak.md) (`voxtral-mini-tts-3`): Voice
## Deprecated & retired models
| Model | Version | API | Deprecation | Retirement | Alternative |
| --- | --- | --- | --- | --- | --- |
| [Old](/models/old.md) | v0 | `mistral-medium-3-5`, `older-latest` | 2025-01-01 | 2099-06-01 | [Example](/models/current.md) |
| [Speech](/models/stt.md) | v0 | `voxtral-mini-2602` | 2025-01-01 | 2099-06-01 | - |
| [Voice](/models/tts.md) | v0 | `voxtral-mini-tts-2603` | 2025-01-01 | 2099-06-01 | - |
| [Expired](/models/gone.md) | v0 | `gone` | 2024-01-01 | 2025-06-01 | - |
| [Offline](/models/offline.md) | v0 | - | - | - | - |
"""
GROQ = """
| Deprecated Model | Shutdown Date | Recommended Replacement Model ID |
| --- | --- | --- |
| org/old | 08/16/25 | org/new or alt/model |
| legacy | 1/6/25 | — |
"""
TOGETHER = """
## Scheduled deprecations
| Removal date | Model | Recommended replacement | Supported by on-demand dedicated endpoints |
| --- | --- | --- | --- |
| 2025-09-14 | `Lab/Old` | | No |
| 2099-09-10 | `Lab/Next` | `Lab/Current` | Yes |
## Deprecation history
### Inference
| Removal date | Model | Supported by on-demand dedicated endpoints |
| --- | --- | --- |
| 2025-09-15 | `Lab/Old` | No |
| **Notes on model support:** | | |
### Fine-tuning
| Removal date | Model | Suggested replacement |
| --- | --- | --- |
| 2025-08-12 | `Lab/Next` | None |
"""
