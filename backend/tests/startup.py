"""Request one real refresh for tests that change upstream fixtures between lifespans."""

import asyncio

from fastapi.testclient import TestClient

from catalog.api import app, application


def wait_for_refresh(client: TestClient) -> None:
    assert client.portal
    if not client.portal.call(asyncio.wait_for, app.state.initial_refresh, 10):
        client.portal.call(application.collect, app)
