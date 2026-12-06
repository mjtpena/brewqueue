"""Pytest defaults: run every test in the test environment with dev tokens."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

# Set before any test module imports api.main, so the app is built for tests.
os.environ["BQ_ENV"] = "test"


@pytest.fixture(autouse=True)
def _test_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Ignore real staff tokens from the developer's shell during tests."""
    monkeypatch.setenv("BQ_ENV", "test")
    monkeypatch.delenv("BQ_OWNER_TOKEN", raising=False)
    monkeypatch.delenv("BQ_BARISTA_TOKEN", raising=False)
    yield
