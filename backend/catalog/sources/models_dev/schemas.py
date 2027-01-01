"""Records specific to the Models.dev manifest and cached provider files."""

from typing import Literal

from pydantic import BaseModel, Field, PositiveInt

from ...schemas.base import Record
from ...schemas.catalog import ModelMetadata, Offering, ProviderInfo
from ...schemas.snapshots import Checked, Downloaded


class ProviderBlock(Record):
    info: ProviderInfo
    models: list[Offering]


class VerifiedShard(Checked):
    digest: str = Field(pattern="^[a-f0-9]{16}$")
    block: ProviderBlock


class ProviderIndexEntry(Record):
    id: str
    name: str
    env: list[str]
    doc: str
    hash: str = Field(pattern="^[a-f0-9]{16}$")
    bytes: PositiveInt
    model_count: PositiveInt
    types: list[str]


class ProviderIndex(BaseModel):
    """Read the upstream version and entries, allowing unrelated manifest metadata."""

    version: Literal[1]
    providers: dict[str, ProviderIndexEntry] = Field(min_length=1)


class DirectoryContents(Record):
    etag: str | None
    hashes: dict[str, str]
    blocks: dict[str, ProviderBlock] = Field(min_length=1)


class Directory(Checked, DirectoryContents):
    """A validated provider directory and its independent verification time."""


class Labs(Downloaded):
    models: dict[str, ModelMetadata] = Field(min_length=1)
