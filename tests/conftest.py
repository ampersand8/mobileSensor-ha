"""Shared test fixtures for the mobilesensor integration."""

from __future__ import annotations

from collections.abc import Generator

import pytest

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    enable_custom_integrations: None,
) -> Generator[None, None, None]:
    """Make the mobilesensor custom_components/ directory loadable in tests."""
    yield
