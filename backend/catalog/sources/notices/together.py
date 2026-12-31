"""Use the serverless inference history ahead of scheduled removals."""

import re
from datetime import date

from ...schemas.snapshots import Notice
from ..documents.tables import tables
from ..feeds import NoticeFeed

URL = "https://docs.together.ai/docs/deprecations"
MODEL = re.compile(r"`([A-Za-z0-9._:/-]+)`")


def parse(text: str) -> dict[str, Notice]:
    scheduled: dict[str, Notice] = {}
    removed: dict[str, Notice] = {}
    for heading, header, rows in tables(text):
        if header[:2] != ["Removal date", "Model"]:
            continue
        if heading not in {"Scheduled deprecations", "Inference"}:
            continue
        for row in rows:
            key = MODEL.fullmatch(row[1])
            if not key:
                continue
            end = date.fromisoformat(row[0])
            if heading == "Inference":
                removed[key[1]] = Notice(status="retired", retirement=end)
            elif header[2] == "Recommended replacement":
                scheduled[key[1]] = Notice(
                    retirement=end, replacements=MODEL.findall(row[2])
                )
    if not removed:
        raise ValueError("Missing Together inference history")
    return scheduled | removed


feed = NoticeFeed("together", "Together notices", URL, parse, URL + ".md")
