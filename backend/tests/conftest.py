import os

import pytest

pytest_plugins = ["tests.test_rich"]


@pytest.fixture(autouse=True)
def isolate_telemetry(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests must not contact an operator's collector or open a configured port."""
    for name in tuple(os.environ):
        if name.startswith("OTEL_"):
            monkeypatch.delenv(name)
