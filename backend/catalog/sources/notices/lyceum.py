"""Scheduled serverless model retirements, keyed by exact Lyceum IDs."""

import re
from datetime import datetime

from ...schemas.snapshots import Notice
from ..documents.tables import tables
from ..feeds import NoticeFeed

URL = "https://docs.lyceum.technology/docs/inference/model-retirements"
MODEL = re.compile(r"`([A-Za-z0-9._-]+/[A-Za-z0-9._-]+)`")


def parse(markdown: str) -> dict[str, Notice]:
    result: dict[str, Notice] = {}
    for heading, header, entries in tables(markdown):
        if heading != "Current status" or header != [
            "Model",
            "Model ID",
            "Retires on",
            "Use instead",
        ]:
            continue
        for _, model, day, target in entries:
            key = MODEL.fullmatch(model)
            replacement = MODEL.fullmatch(target)
            if not key or not replacement or key[1] in result:
                raise ValueError("Invalid Lyceum retirement")
            result[key[1]] = Notice(
                retirement=datetime.strptime(day, "%d %B %Y").date(),
                replacements=[replacement[1]],
            )
    if not result:
        raise ValueError("Missing Lyceum retirements")
    return result


feed = NoticeFeed("lyceum", "Lyceum notices", URL, parse, URL + ".md")
