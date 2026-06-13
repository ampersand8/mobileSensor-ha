"""Tests for the polling coordinator (per-schedule model)."""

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


def _state() -> dict:
    return {
        "battery": {"level": 85, "isCharging": True, "isFull": False},
        "isRooted": False,
        "torchOn": True,
        "directChargingState": None,
    }


def _schedules() -> list[dict]:
    return [
        {"id": "garage", "name": "Garage Meter", "isActive": True, "countdown": "00:04:30"},
        {"id": "bench", "name": "Lab Bench", "isActive": True, "countdown": "00:00:20"},
    ]


async def test_coordinator_merges_state_and_schedules(hass: HomeAssistant) -> None:
    api = MagicMock()
    api.get_state = AsyncMock(return_value=_state())
    api.get_schedules = AsyncMock(return_value=_schedules())

    coordinator = MobileSensorCoordinator(hass, api, _make_entry())
    result = await coordinator._async_update_data()

    assert result["battery"] == {"level": 85, "isCharging": True, "isFull": False}
    assert result["isRooted"] is False
    assert result["torchOn"] is True
    assert result["directChargingState"] is None
    assert result["schedules"] == _schedules()
    assert set(result.keys()) == {
        "battery",
        "isRooted",
        "torchOn",
        "directChargingState",
        "schedules",
    }

    # .data must be populated for the .schedules / .schedule(id) accessors to work.
    coordinator.data = result
    assert coordinator.schedules == _schedules()
    assert coordinator.schedule("garage") == _schedules()[0]
    assert coordinator.schedule("bench") == _schedules()[1]
    assert coordinator.schedule("nope") is None


async def test_coordinator_maps_auth_error_to_reauth(hass: HomeAssistant) -> None:
    api = MagicMock()
    api.get_state = AsyncMock(side_effect=AuthError("nope"))
    api.get_schedules = AsyncMock(return_value=_schedules())

    coordinator = MobileSensorCoordinator(hass, api, _make_entry())
    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()


async def test_coordinator_maps_connect_error_to_update_failed(
    hass: HomeAssistant,
) -> None:
    api = MagicMock()
    api.get_state = AsyncMock(side_effect=ConnectError("down"))
    api.get_schedules = AsyncMock(return_value=_schedules())

    coordinator = MobileSensorCoordinator(hass, api, _make_entry())
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_coordinator_maps_schedules_http_error_to_update_failed(
    hass: HomeAssistant,
) -> None:
    """A failure on EITHER endpoint (here get_schedules) surfaces as UpdateFailed."""
    api = MagicMock()
    api.get_state = AsyncMock(return_value=_state())
    api.get_schedules = AsyncMock(side_effect=HttpError("500"))

    coordinator = MobileSensorCoordinator(hass, api, _make_entry())
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
