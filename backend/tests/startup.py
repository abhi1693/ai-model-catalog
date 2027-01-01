"""Synchronize checks that need the first upstream refresh after a warm start."""

import asyncio

from fastapi.testclient import TestClient

from catalog.api import app


def wait_for_refresh(client: TestClient) -> None:
    assert client.portal
    client.portal.call(asyncio.wait_for, app.state.initial_refresh, 10)
