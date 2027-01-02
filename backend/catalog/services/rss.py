"""RSS 2.0 over the same verified updates as the catalog change log."""

import re
from email.utils import format_datetime
from hashlib import sha256
from html import escape
from urllib.parse import quote, urlencode
from xml.etree import ElementTree as xml

from ..schemas.catalog import SourceOrigin
from ..schemas.changes import ChangeFilters, ChangePage, ChangeValue, Kind
from .publication import Document

TITLES: dict[Kind, str] = {
    "listed": "First seen in catalog",
    "price": "Pricing",
    "schedule": "Scheduled rates",
    "limits": "Limits",
    "lifecycle": "Availability",
    "capabilities": "Capabilities",
    "evidence": "Sources",
}
ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def add(parent: xml.Element, name: str, value: str, **attrs: str) -> None:
    xml.SubElement(parent, name, attrs).text = ILLEGAL.sub("", value)


def description(row: ChangeValue) -> str:
    def origin(value: SourceOrigin | None) -> str:
        return f" ({value.replace('_', ' ')})" if value else ""

    body = row.after or ("Unpriced" if row.unit else "Removed")
    body += origin(row.after_origin)
    if row.before:
        body = (
            row.before
            + origin(row.before_origin)
            + ((" " + row.unit) if row.unit and not row.after else "")
            + " → "
            + body
        )
    return escape(
        f"{row.label} {body}" + (" " + row.unit if row.unit and row.after else "")
    )


def feed(
    page: ChangePage, filters: ChangeFilters, site: str, api: str, path: str
) -> Document:
    query = urlencode(filters.model_dump(mode="json", exclude_none=True))
    suffix = "?" + query if query else ""
    root = xml.Element(
        "rss", version="2.0", attrib={"xmlns:atom": "http://www.w3.org/2005/Atom"}
    )
    channel = xml.SubElement(root, "channel")
    scope: list[str] = []
    for value in (filters.provider, filters.upstream_id, filters.q):
        if value:
            scope.append(value)
    if filters.kind:
        scope.append(TITLES[filters.kind])
    add(
        channel,
        "title",
        " · ".join(
            ["AI Model Catalog", *scope] if scope else ["AI Model Catalog changes"]
        ),
    )
    add(channel, "link", site + "/changes" + suffix)
    add(
        channel,
        "description",
        "Observed changes to public model prices, capabilities, limits and availability.",
    )
    xml.SubElement(
        channel,
        "atom:link",
        href=api + path + suffix,
        rel="self",
        type="application/rss+xml",
    )
    if page.items:
        add(
            channel,
            "lastBuildDate",
            format_datetime(page.items[0].observed_at, usegmt=True),
        )
    for event in page.items:
        item = xml.SubElement(channel, "item")
        identity = event.provider + "/" + event.upstream_id
        title = TITLES[filters.kind or event.kinds[0]]
        add(item, "title", f"{event.name} · {event.provider} · {title}")
        add(item, "link", site + "/models/" + quote(identity, safe="/"))
        key = sha256(
            f"{identity}\n{event.observed_at.isoformat()}".encode()
        ).hexdigest()
        add(item, "guid", "urn:sha256:" + key, isPermaLink="false")
        add(item, "pubDate", format_datetime(event.observed_at, usegmt=True))
        for kind in event.kinds:
            add(item, "category", TITLES[kind])
        parts = [escape(identity)]
        for detail in event.details:
            parts.append(description(detail))
            parts.extend(description(value) for value in detail.route_changes)
        add(item, "description", "<br>".join(parts))
    body = xml.tostring(root, encoding="utf-8", xml_declaration=True)
    return Document(body, sha256(body).hexdigest())
