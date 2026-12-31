"""Retain authoritative notices separately from the current list of offerings."""

from collections.abc import Mapping
from pathlib import Path

from ..schemas.snapshots import Announcements, Notice, Snapshot
from ..services.history import History

NOTICE_REVISION = 2


def retain_notices(
    path: Path,
    provider: str,
    url: str,
    previous: Snapshot | Announcements | None,
    published: Mapping[str, Notice | None],
) -> dict[str, Notice]:
    """Omission is not withdrawal. Only an explicit cancellation clears a notice."""
    known: dict[str, Notice] = {}
    if (
        not previous
        or not previous.receipt
        or previous.receipt.revision < NOTICE_REVISION
    ):
        known.update(History(path).retirements(provider, url))
        if isinstance(previous, Snapshot):
            for model in previous.models:
                if model.notice_source == url and model.retirement:
                    known[model.upstream_id] = Notice(
                        retirement=model.retirement, replacements=model.replacements
                    )
    if previous:
        known.update(previous.notices)
    result: dict[str, Notice] = {}
    for key, prior in known.items():
        if not prior.retained and previous:
            prior = prior.model_copy(
                update={"retained": True, "last_seen": previous.checked_at}
            )
        result[key] = prior
    for key, notice in published.items():
        if notice is None:
            result.pop(key, None)
            continue
        old = result.get(key)
        if old and old.retirement and not notice.retirement:
            notice = notice.model_copy(
                update={
                    "retirement": old.retirement,
                    "retained": True,
                    "last_seen": old.last_seen,
                }
            )
        result[key] = notice
    return result
