"""Records specific to the Models.dev manifest and cached provider files."""

from pydantic import Field, PositiveInt

from ...schemas.base import Record
from ...schemas.catalog import ModelMetadata, Offering, ProviderInfo
from ...schemas.snapshots import Checked, Downloaded


class ProviderBlock(Record):
    info: ProviderInfo
    models: list[Offering]


class ProviderIndexEntry(Record):
    id: str
    name: str
    env: list[str]
    doc: str
    hash: str = Field(pattern="^[a-f0-9]{16}$")
    bytes: PositiveInt
    model_count: PositiveInt
    types: list[str]


class Directory(Checked):
    etag: str | None
    hashes: dict[str, str]
    blocks: dict[str, ProviderBlock] = Field(min_length=1)


class Labs(Downloaded):
    models: dict[str, ModelMetadata] = Field(min_length=1)
