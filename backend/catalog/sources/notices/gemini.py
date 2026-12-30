import re
from datetime import datetime

from ...schemas.snapshots import Notice
from ..feeds import NoticeFeed
from .identifiers import ID

URL = "https://aistudio.google.com/docs/deprecations"


def parse(markdown: str) -> dict[str, Notice]:
    """Google's Markdown uses HTML tables with inline code for exact IDs."""
    results: dict[str, Notice] = {}
    for table in re.findall(r"<table\b[^>]*>(.*?)</table>", markdown, re.DOTALL):
        header, _, body = table.partition("</thead>")
        if (
            not body
            or not re.search(r"<th>\s*Model\s*</th>", header)
            or "Shutdown date" not in header
            or "Recommended replacement" not in header
        ):
            continue
        for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", body, re.DOTALL):
            cells = [
                value.strip()
                for value in re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", row, re.DOTALL)
            ]
            if len(cells) != 4:
                raise ValueError("Invalid model retirement row")
            name, _, date_text, recommendation = cells
            if date_text == "No shutdown date announced":
                continue
            ids = ID.findall(name)
            if len(ids) != 1:
                continue
            # Some endpoints route to the successor automatically. A transition
            # date in such a row doesn't imply that the old endpoint goes away.
            note = " ".join(recommendation.lower().split())
            redirect = any(
                term in note
                for term in (
                    "automatically route",
                    "automatic routing",
                    "not shutting down",
                    "stays active",
                )
            )
            if date_text == "N/A" and not redirect:
                continue
            retirement = (
                None if redirect else datetime.strptime(date_text, "%B %d, %Y").date()
            )
            first = recommendation.split("\n\n", 1)[0].split(" (", 1)[0]
            replacements = ID.findall(first) if first.startswith(("`", "[`")) else []
            if ids[0] in results:
                raise ValueError("Duplicate Gemini notice")
            results[ids[0]] = Notice(retirement=retirement, replacements=replacements)
    if not results:
        raise ValueError("Missing Gemini model retirements")
    return results


feed = NoticeFeed(
    provider="gemini",
    name="Google notices",
    url=URL,
    document_url=URL + ".md",
    parse=parse,
)
