"""Validated source data kept on disk between successful refreshes."""

from datetime import date, datetime
from typing import Literal, Self

from pydantic import Field, model_validator

from .base import Record
from .catalog import Offering


class Notice(Record):
    status: Literal["deprecated", "retired"] = "deprecated"
    retirement: date | None = None
    replacements: list[str]


class Checked(Record):
    checked_at: datetime


class Snapshot(Checked):
    models: list[Offering] = Field(min_length=1)

    @model_validator(mode="after")
    def unique(self) -> Self:
        if len({(m.provider, m.upstream_id) for m in self.models}) != len(self.models):
            raise ValueError("Duplicate provider model")
        return self


class Announcements(Checked):
    notices: dict[str, Notice] = Field(min_length=1)
