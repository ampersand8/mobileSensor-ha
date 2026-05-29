"""Switch entities: capture loop and flash."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import MobileSensorPollEntity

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
            FlashSwitch(runtime.coordinator),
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


class FlashSwitch(MobileSensorPollEntity, SwitchEntity):
    """Camera torch toggle via /api/flash.

    State follows ``/api/state.torchOn``. Writes are applied optimistically for a
    snappy UI and reconciled on the next coordinator refresh. If the phone runs an
    older app build that doesn't report ``torchOn``, the switch falls back to the
    last command we sent.
    """

    _attr_device_class = SwitchDeviceClass.SWITCH

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, key="flash")
        self._api = coordinator.api
        self._optimistic: bool | None = None

    @property
    def is_on(self) -> bool | None:
        value = (self.coordinator.data or {}).get("torchOn")
        if value is not None:
            return bool(value)
        return self._optimistic

    async def async_turn_on(self, **_: Any) -> None:
        await self._api.set_flash(True)
        self._optimistic = True
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **_: Any) -> None:
        await self._api.set_flash(False)
        self._optimistic = False
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()
