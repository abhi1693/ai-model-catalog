"""Run the real worker task against the test's upstream HTTP responses."""

import httpx
from fastapi.testclient import TestClient

from catalog import worker
from catalog.api import app
from catalog.api.monitoring import active
from catalog.services.collection import Summary, collect

transport: httpx.AsyncBaseTransport | None = None


async def synchronize(automatic: bool = False) -> Summary | None:
    assert transport is not None, "Provide deterministic upstream HTTP responses"
    return await collect(
        manual=not automatic, transport=transport, telemetry=active(app)
    )


def publish(client: TestClient) -> None:
    assert client.portal
    client.portal.call(synchronize)


async def run_scheduler() -> None:
    assert transport is not None
    await worker.schedule(None, telemetry=active(app), transport=transport)
