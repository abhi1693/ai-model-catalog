from annotated_types import Interval
from pydantic import BaseModel, ConfigDict


class Record(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, str_min_length=1
    )


def bounds(minimum: int, maximum: int | None = None) -> Interval:
    """Inclusive limits shared by the API, browser and agent tool schemas."""
    return Interval(ge=minimum, le=maximum)
