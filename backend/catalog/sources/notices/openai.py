from datetime import datetime

from ...schemas.snapshots import Notice
from ..feeds import NoticeFeed
from .identifiers import ID

URL = "https://developers.openai.com/api/docs/deprecations"


def parse(markdown: str) -> dict[str, Notice]:
    section = markdown.partition("## Upcoming deprecations")[2].partition("\n## ")[0]
    results: dict[str, Notice] = {}
    for row in section.splitlines():
        if not row.startswith("|"):
            continue
        cells = [cell.strip() for cell in row.strip("|").split("|")]
        if len(cells) != 5 or cells[2] != "Deprecated":
            continue
        shutdown, affected, _, replacement, _ = cells
        notice = Notice(
            retirement=datetime.strptime(shutdown.strip("*"), "%b %d, %Y").date(),
            replacements=ID.findall(replacement),
        )
        for model in ID.findall(affected):
            if model in results:
                raise ValueError("Duplicate retirement")
            results[model] = notice
    if not results:
        raise ValueError("Missing OpenAI deprecation table")
    return results


feed = NoticeFeed(
    provider="openai",
    name="OpenAI notices",
    url=URL,
    document_url=URL + ".md",
    parse=parse,
)
