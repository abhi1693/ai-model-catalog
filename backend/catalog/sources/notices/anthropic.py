from datetime import datetime
from itertools import pairwise

from ...schemas.snapshots import Notice
from ..claude import ALIASES
from ..feeds import NoticeFeed
from .identifiers import ID

URL = "https://platform.claude.com/docs/en/about-claude/model-deprecations"


def parse(markdown: str) -> dict[str, Notice]:
    """Only the history confirms dates. The status table has tentative dates."""
    status, sep, history = markdown.partition("## Deprecation history")
    if not sep or "## Model status" not in status:
        raise ValueError("Missing model status or history")
    results: dict[str, Notice] = {}
    for row in status.split("## Model status", 1)[1].splitlines():
        cells = [cell.strip() for cell in row.strip("|").split("|")]
        if len(cells) == 4 and cells[1] in {"Deprecated", "Retired"}:
            name = cells[0].strip("`")
            results[name] = Notice(
                status="retired" if cells[1] == "Retired" else "deprecated",
                replacements=[],
            )
    lines = history.partition("\n## ")[0].splitlines()
    entries = [line.strip() for line in lines if line.strip()]
    for row, following in pairwise([*entries, ""]):
        cells = [cell.strip() for cell in row.strip("|").split("|")]
        if len(cells) != 3 or not row.startswith("|"):
            continue
        for key in ID.findall(cells[1]):
            if key in results:
                results[key].retirement = datetime.strptime(
                    cells[0], "%B %d, %Y"
                ).date()
                results[key].replacements = ID.findall(cells[2])
                alias = ALIASES.get(key)
                if alias and following.startswith(
                    f"This retirement includes `{alias}`"
                ):
                    results.setdefault(alias, results[key].model_copy(deep=True))
    if not results or not any(m.retirement for m in results.values()):
        raise ValueError("Missing Claude model retirements")
    return results


feed = NoticeFeed(
    provider="anthropic",
    name="Anthropic notices",
    url=URL,
    document_url=URL + ".md",
    parse=parse,
    revision=3,
)
