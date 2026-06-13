"""Switch entities: per-schedule enable/disable and the device-global flash."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import MobileSensorPollEntity, SchedulePollEntity, setup_schedule_entities

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = hass.data[DOMAIN][entry.entry_id]
    coordinator = runtime.coordinator

    async_add_entities([FlashSwitch(coordinator)])

    def build(schedule: dict[str, Any]) -> list[Entity]:
        sid = schedule["id"]
        name = schedule.get("name") or sid
        return [ScheduleEnabledSwitch(coordinator, sid, name)]

    setup_schedule_entities(entry, coordinator, async_add_entities, build)


class ScheduleEnabledSwitch(SchedulePollEntity, SwitchEntity):
    """Start/pause exactly this schedule. State follows the schedule's ``enabled`` flag."""

    _attr_device_class = SwitchDeviceClass.SWITCH

    def __init__(self, coordinator, schedule_id: str, schedule_name: str) -> None:
        super().__init__(coordinator, schedule_id, schedule_name, key="enabled")
        self._api = coordinator.api

    @property
    def is_on(self) -> bool | None:
        value = (self.schedule_data or {}).get("enabled")
        return bool(value) if value is not None else None

    async def async_turn_on(self, **_: Any) -> None:
        await self._api.enable_schedule(self._schedule_id)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **_: Any) -> None:
        await self._api.disable_schedule(self._schedule_id)
        await self.coordinator.async_request_refresh()


class FlashSwitch(MobileSensorPollEntity, SwitchEntity):
    """Camera torch toggle via /api/flash.

    State follows ``/api/state.torchOn``. Writes are applied optimistically for a snappy UI
    and reconciled on the next coordinator refresh.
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
