"""Tests for the polling coordinator."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.mobilesensor.api import AuthError, ConnectError, HttpError
from custom_components.mobilesensor.coordinator import MobileSensorCoordinator


def _make_entry() -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "test_entry"
    return entry


async def test_coordinator_returns_state_payload(hass: HomeAssistant) -> None:
    api = MagicMock()
    api.get_state = AsyncMock(return_value={"isActive": True})

    coordinator = MobileSensorCoordinator(hass, api, _make_entry())
    result = await coordinator._async_update_data()
    assert result == {"isActive": True}


async def test_coordinator_maps_auth_error_to_reauth(hass: HomeAssistant) -> None:
    api = MagicMock()
    api.get_state = AsyncMock(side_effect=AuthError("nope"))

    coordinator = MobileSensorCoordinator(hass, api, _make_entry())
    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()


async def test_coordinator_maps_connect_error_to_update_failed(
    hass: HomeAssistant,
) -> None:
    api = MagicMock()
    api.get_state = AsyncMock(side_effect=ConnectError("down"))

    coordinator = MobileSensorCoordinator(hass, api, _make_entry())
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_coordinator_maps_http_error_to_update_failed(
    hass: HomeAssistant,
) -> None:
    api = MagicMock()
    api.get_state = AsyncMock(side_effect=HttpError("500"))

    coordinator = MobileSensorCoordinator(hass, api, _make_entry())
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
