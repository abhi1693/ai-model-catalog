"""Extract only standalone provider logos from a reviewed Models.dev source archive.

Run from the project root: python scripts/sync-provider-icons.py < source.tar.gz
"""

import re
import sys
import tarfile
from pathlib import Path
from xml.etree import ElementTree

public = Path("frontend/public")
logos = public / "logos"
logos.mkdir(exist_ok=True)
with tarfile.open(fileobj=sys.stdin.buffer, mode="r|gz") as archive:
    for item in archive:
        match = re.fullmatch(
            r"[^/]+/providers/([A-Za-z0-9][A-Za-z0-9._-]*)/logo.svg", item.name
        )
        if not match or not item.isfile() or item.size > 250_000:
            continue
        entry = archive.extractfile(item)
        if not entry:
            raise ValueError(item.name)
        svg = entry.read()
        root = ElementTree.fromstring(svg)
        if root.tag != "{http://www.w3.org/2000/svg}svg":
            raise ValueError(item.name)
        for node in root.iter():
            if node.tag.split("}")[-1].lower() in {"script", "foreignobject", "iframe"}:
                raise ValueError(item.name)
            for key, value in node.attrib.items():
                name = key.split("}")[-1].lower()
                if name.startswith("on") or (
                    name == "href"
                    and not value.startswith(
                        ("#", "data:image/png;base64,", "data:image/jpeg;base64,")
                    )
                ):
                    raise ValueError(item.name)
        (logos / (match[1] + ".svg")).write_bytes(svg)
