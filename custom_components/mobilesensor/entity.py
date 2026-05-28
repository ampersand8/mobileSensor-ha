"""Shared entity base classes — DeviceInfo, naming, push/poll mixins."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_MODEL,
    CONF_SW_VERSION,
    DOMAIN,
    MANUFACTURER,
    SIGNAL_READING,
)
from .coordinator import MobileSensorCoordinator
from .webhook import Reading


def build_device_info(entry: ConfigEntry, host: str, port: int) -> DeviceInfo:
    """Return the shared DeviceInfo for all entities of this phone."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.data[CONF_DEVICE_ID])},
        name=entry.data.get(CONF_DEVICE_NAME) or entry.title,
        manufacturer=MANUFACTURER,
        model=entry.data.get(CONF_MODEL) or None,
        sw_version=entry.data.get(CONF_SW_VERSION) or None,
        configuration_url=f"http://{host}:{port}/",
    )


class MobileSensorPollEntity(CoordinatorEntity[MobileSensorCoordinator]):
    """Entity whose state comes from the polled /api/state coordinator."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: MobileSensorCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.entry
        self._attr_unique_id = f"{entry.data[CONF_DEVICE_ID]}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = build_device_info(
            entry, entry.data["host"], entry.data["port"]
        )


class MobileSensorPushEntity(Entity):
    """Entity whose state is pushed via the webhook dispatcher signal."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self, coordinator: MobileSensorCoordinator, key: str
    ) -> None:
        # Push entities don't subclass CoordinatorEntity, but we still need
        # the entry data and the coordinator's API for restoration calls.
        self._coordinator = coordinator
        entry = coordinator.entry
        self._entry = entry
        self._attr_unique_id = f"{entry.data[CONF_DEVICE_ID]}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = build_device_info(
            entry, entry.data["host"], entry.data["port"]
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to webhook readings for this entry."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_READING}_{self._entry.entry_id}",
                self._handle_reading,
            )
        )

    def _handle_reading(self, reading: Reading) -> None:  # pragma: no cover - subclass
        raise NotImplementedError
