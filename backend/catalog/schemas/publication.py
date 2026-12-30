from typing import Literal

from .base import Record
from .catalog import Offering, ProviderInfo, Source


class Shard(Record):
    schema_version: Literal[1] = 1
    provider: ProviderInfo
    models: list[Offering]


class Entry(ProviderInfo):
    model_count: int
    types: list[str]
    path: str
    sha256: str
    bytes: int


class Manifest(Record):
    schema_version: Literal[1] = 1
    sources: list[Source]
    providers: dict[str, Entry]
