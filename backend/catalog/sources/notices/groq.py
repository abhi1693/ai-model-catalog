"""Only explicit shutdown and replacement columns carry lifecycle facts."""

import re
from datetime import datetime

from ...schemas.snapshots import Notice
from ..documents.tables import tables
from ..feeds import NoticeFeed

URL = "https://console.groq.com/docs/deprecations"
MODEL = re.compile(r"[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*")


def parse(text: str) -> dict[str, Notice]:
    results: dict[str, Notice] = {}
    for _, header, rows in tables(text):
        if header[0] not in {"Model ID", "Deprecated Model"} or header[1:] != [
            "Shutdown Date",
            "Recommended Replacement Model ID",
        ]:
            continue
        for key, day, choices in rows:
            if not MODEL.fullmatch(key):
                continue
            candidates = choices.split(" or ")
            replacements = candidates if all(map(MODEL.fullmatch, candidates)) else []
            notice = Notice(
                retirement=datetime.strptime(day, "%m/%d/%y").date(),
                replacements=replacements,
            )
            # Groq keeps the newest bulletin first, including revised dates.
            results.setdefault(key, notice)
    if not results:
        raise ValueError("Missing Groq shutdown dates")
    return results


feed = NoticeFeed("groq", "Groq notices", URL, parse, URL + ".md")
