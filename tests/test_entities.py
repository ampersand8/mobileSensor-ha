"""Behavioural tests for the switch and button entities."""

from __future__ import annotations

from typing import Any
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
from custom_components.mobilesensor.switch import FlashSwitch, ScheduleEnabledSwitch


def _coordinator(
    data: dict | None = None, *, schedule: dict | None = None
) -> MagicMock:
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
    coordinator.data = data if data is not None else {}
    coordinator.last_update_success = True
    coordinator.api = MagicMock(
        enable_schedule=AsyncMock(),
        disable_schedule=AsyncMock(),
        capture_schedule=AsyncMock(),
        set_flash=AsyncMock(),
    )
    coordinator.async_request_refresh = AsyncMock()

    def _lookup(sid: str) -> dict[str, Any] | None:
        if schedule is not None and schedule.get("id") == sid:
            return schedule
        return None

    coordinator.schedule = _lookup
    coordinator.schedules = [schedule] if schedule is not None else []
    return coordinator


def _bench_schedule(**overrides: Any) -> dict[str, Any]:
    sched = {"id": "bench", "name": "Lab Bench", "enabled": True, "isActive": True}
    sched.update(overrides)
    return sched


async def test_schedule_enabled_switch_reflects_state_and_controls(
    hass: HomeAssistant,
) -> None:
    schedule = _bench_schedule(enabled=True)
    coordinator = _coordinator(schedule=schedule)
    switch = ScheduleEnabledSwitch(coordinator, "bench", "Lab Bench")

    assert switch.is_on is True

    await switch.async_turn_off()
    coordinator.api.disable_schedule.assert_awaited_once_with("bench")
    coordinator.async_request_refresh.assert_awaited()

    await switch.async_turn_on()
    coordinator.api.enable_schedule.assert_awaited_once_with("bench")


async def test_schedule_enabled_switch_reflects_disabled(hass: HomeAssistant) -> None:
    coordinator = _coordinator(schedule=_bench_schedule(enabled=False))
    switch = ScheduleEnabledSwitch(coordinator, "bench", "Lab Bench")
    assert switch.is_on is False


async def test_schedule_enabled_switch_unknown_when_schedule_missing(
    hass: HomeAssistant,
) -> None:
    # No matching schedule -> coordinator.schedule(id) returns None.
    coordinator = _coordinator(schedule=_bench_schedule())
    switch = ScheduleEnabledSwitch(coordinator, "garage", "Garage Meter")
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
    coordinator = _coordinator(schedule=_bench_schedule())
    button = CaptureNowButton(coordinator, coordinator.api, "bench", "Lab Bench")

    await button.async_press()
    coordinator.api.capture_schedule.assert_awaited_once_with("bench")
