"""Buttons: trigger a one-off capture."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import build_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([CaptureNowButton(runtime.coordinator, runtime.api)])


class CaptureNowButton(ButtonEntity):
    """Trigger a single immediate OCR capture, ignoring the scheduler."""

    _attr_has_entity_name = True
    _attr_translation_key = "capture_now"

    def __init__(self, coordinator, api) -> None:
        entry = coordinator.entry
        self._api = api
        self._attr_unique_id = f"{entry.data['device_id']}_capture_now"
        self._attr_device_info = build_device_info(
            entry, entry.data["host"], entry.data["port"]
        )

    async def async_press(self) -> None:
        await self._api.capture_now()
