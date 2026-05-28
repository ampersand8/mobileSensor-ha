"""Buttons: trigger a one-off capture for a schedule."""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import build_schedule_device_info, setup_schedule_entities


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = hass.data[DOMAIN][entry.entry_id]
    coordinator = runtime.coordinator
    api = runtime.api

    def build(schedule: dict[str, Any]) -> list[Entity]:
        sid = schedule["id"]
        name = schedule.get("name") or sid
        return [CaptureNowButton(coordinator, api, sid, name)]

    setup_schedule_entities(entry, coordinator, async_add_entities, build)


class CaptureNowButton(ButtonEntity):
    """Trigger a single immediate capture for one schedule, ignoring its scheduler."""

    _attr_has_entity_name = True
    _attr_translation_key = "capture_now"

    def __init__(self, coordinator, api, schedule_id: str, schedule_name: str) -> None:
        entry = coordinator.entry
        self._api = api
        self._schedule_id = schedule_id
        self._attr_unique_id = f"{entry.data['device_id']}_{schedule_id}_capture_now"
        self._attr_device_info = build_schedule_device_info(
            entry, entry.data["host"], entry.data["port"], schedule_id, schedule_name
        )

    async def async_press(self) -> None:
        await self._api.capture_schedule(self._schedule_id)
