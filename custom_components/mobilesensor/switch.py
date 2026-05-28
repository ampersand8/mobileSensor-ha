"""Switch entities: capture loop and flash."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import MobileSensorPollEntity, build_device_info

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            CaptureLoopSwitch(runtime.coordinator),
            FlashSwitch(runtime.coordinator, runtime.api),
        ]
    )


class CaptureLoopSwitch(MobileSensorPollEntity, SwitchEntity):
    """Start/stop the OCR capture loop. State follows /api/state.isActive."""

    _attr_device_class = SwitchDeviceClass.SWITCH

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, key="capture_loop")
        self._api = coordinator.api

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data or {}
        value = data.get("isActive")
        return bool(value) if value is not None else None

    async def async_turn_on(self, **_: Any) -> None:
        await self._api.start()
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **_: Any) -> None:
        await self._api.stop()
        await self.coordinator.async_request_refresh()


class FlashSwitch(SwitchEntity):
    """Immediate camera torch toggle via /api/flash.

    The app's REST API doesn't expose current torch state, so this switch is
    optimistic — it reflects the last command we sent.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "flash"
    _attr_assumed_state = True
    _attr_should_poll = False

    def __init__(self, coordinator, api) -> None:
        entry = coordinator.entry
        self._entry = entry
        self._api = api
        self._is_on = False
        self._attr_unique_id = f"{entry.data['device_id']}_flash"
        self._attr_device_info = build_device_info(
            entry, entry.data["host"], entry.data["port"]
        )

    @property
    def is_on(self) -> bool:
        return self._is_on

    async def async_turn_on(self, **_: Any) -> None:
        await self._api.set_flash(True)
        self._is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **_: Any) -> None:
        await self._api.set_flash(False)
        self._is_on = False
        self.async_write_ha_state()
