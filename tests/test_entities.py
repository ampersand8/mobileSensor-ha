"""Behavioural tests for the switch and button entities."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT
from homeassistant.core import HomeAssistant

from custom_components.mobilesensor.button import CaptureNowButton
from custom_components.mobilesensor.const import (
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_MODEL,
    CONF_SW_VERSION,
)
from custom_components.mobilesensor.switch import CaptureLoopSwitch, FlashSwitch


def _coordinator(data: dict) -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "e1"
    entry.title = "Pixel 7"
    entry.data = {
        CONF_HOST: "192.168.1.5",
        CONF_PORT: 8080,
        CONF_PASSWORD: "",
        CONF_DEVICE_ID: "abc-123",
        CONF_DEVICE_NAME: "Pixel 7",
        CONF_MODEL: "Pixel 7",
        CONF_SW_VERSION: "0.2.0",
    }
    coordinator = MagicMock()
    coordinator.entry = entry
    coordinator.data = data
    coordinator.api = MagicMock(
        start=AsyncMock(),
        stop=AsyncMock(),
        set_flash=AsyncMock(),
        capture_now=AsyncMock(),
    )
    coordinator.async_request_refresh = AsyncMock()
    return coordinator


async def test_capture_loop_switch_reflects_state_and_controls(
    hass: HomeAssistant,
) -> None:
    coordinator = _coordinator({"isActive": True})
    switch = CaptureLoopSwitch(coordinator)

    assert switch.is_on is True

    await switch.async_turn_off()
    coordinator.api.stop.assert_awaited_once()
    coordinator.async_request_refresh.assert_awaited()

    await switch.async_turn_on()
    coordinator.api.start.assert_awaited_once()


async def test_capture_loop_switch_unknown_when_no_data(hass: HomeAssistant) -> None:
    switch = CaptureLoopSwitch(_coordinator({}))
    assert switch.is_on is None


async def test_flash_switch_reflects_torch_state(hass: HomeAssistant) -> None:
    assert FlashSwitch(_coordinator({"torchOn": True})).is_on is True
    assert FlashSwitch(_coordinator({"torchOn": False})).is_on is False


async def test_flash_switch_optimistic_fallback_when_torch_absent(
    hass: HomeAssistant,
) -> None:
    """Older app builds don't report torchOn — fall back to the last command."""
    coordinator = _coordinator({})
    switch = FlashSwitch(coordinator)
    # State writes need a live entity; the assertion here is about behaviour.
    switch.async_write_ha_state = MagicMock()

    assert switch.is_on is None  # unknown until we send a command

    await switch.async_turn_on()
    coordinator.api.set_flash.assert_awaited_once_with(True)
    coordinator.async_request_refresh.assert_awaited()
    assert switch.is_on is True

    await switch.async_turn_off()
    coordinator.api.set_flash.assert_awaited_with(False)
    assert switch.is_on is False


async def test_capture_now_button_triggers_capture(hass: HomeAssistant) -> None:
    coordinator = _coordinator({})
    button = CaptureNowButton(coordinator, coordinator.api)

    await button.async_press()
    coordinator.api.capture_now.assert_awaited_once()
