"""Shared entity base classes — DeviceInfo, naming, push/poll mixins.

The phone is one HA device. Each schedule is modelled as a *sub-device* linked to the
phone via ``via_device`` so its entities group together in the UI ("Lab Bench", "Garage
Meter", …). Genuinely phone-wide entities (battery, charging, rooted, flash, camera) stay
on the phone device; everything schedule-scoped lives on the schedule sub-device.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_MODEL,
    CONF_SW_VERSION,
    DOMAIN,
    MANUFACTURER,
    SCHEDULE_DEVICE_PREFIX,
    SIGNAL_READING,
)
from .coordinator import MobileSensorCoordinator
from .webhook import Reading


def build_device_info(entry: ConfigEntry, host: str, port: int) -> DeviceInfo:
    """Return the shared DeviceInfo for the phone (device-global entities)."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.data[CONF_DEVICE_ID])},
        name=entry.data.get(CONF_DEVICE_NAME) or entry.title,
        manufacturer=MANUFACTURER,
        model=entry.data.get(CONF_MODEL) or None,
        sw_version=entry.data.get(CONF_SW_VERSION) or None,
        configuration_url=f"http://{host}:{port}/",
    )


def schedule_device_id(entry: ConfigEntry, schedule_id: str) -> str:
    """Stable device-registry id for a schedule sub-device."""
    return f"{entry.data[CONF_DEVICE_ID]}_{SCHEDULE_DEVICE_PREFIX}_{schedule_id}"


def build_schedule_device_info(
    entry: ConfigEntry, host: str, port: int, schedule_id: str, schedule_name: str
) -> DeviceInfo:
    """DeviceInfo for one schedule, linked to the phone via ``via_device``."""
    return DeviceInfo(
        identifiers={(DOMAIN, schedule_device_id(entry, schedule_id))},
        name=schedule_name or schedule_id,
        manufacturer=MANUFACTURER,
        model="Schedule",
        via_device=(DOMAIN, entry.data[CONF_DEVICE_ID]),
        configuration_url=f"http://{host}:{port}/",
    )


class MobileSensorPollEntity(CoordinatorEntity[MobileSensorCoordinator]):
    """Device-global entity whose state comes from the polled coordinator."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: MobileSensorCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.entry
        self._attr_unique_id = f"{entry.data[CONF_DEVICE_ID]}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = build_device_info(entry, entry.data["host"], entry.data["port"])


class SchedulePollEntity(CoordinatorEntity[MobileSensorCoordinator]):
    """Per-schedule entity whose state comes from the polled coordinator."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: MobileSensorCoordinator, schedule_id: str, schedule_name: str, key: str
    ) -> None:
        super().__init__(coordinator)
        self._schedule_id = schedule_id
        entry = coordinator.entry
        self._attr_unique_id = f"{entry.data[CONF_DEVICE_ID]}_{schedule_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = build_schedule_device_info(
            entry, entry.data["host"], entry.data["port"], schedule_id, schedule_name
        )

    @property
    def schedule_data(self) -> dict[str, Any] | None:
        """This schedule's latest dict from the coordinator, or None if removed."""
        return self.coordinator.schedule(self._schedule_id)

    @property
    def available(self) -> bool:
        """Unavailable once the schedule is deleted on the phone."""
        return super().available and self.schedule_data is not None


class SchedulePushEntity(Entity):
    """Per-schedule entity whose state is pushed via webhook readings.

    Readings are attributed by the stable ``schedule_id`` carried in the envelope, falling
    back to the schedule name only if an older payload omitted the id.
    """

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        coordinator: MobileSensorCoordinator,
        schedule_id: str,
        schedule_name: str,
        key: str,
    ) -> None:
        self._coordinator = coordinator
        self._schedule_id = schedule_id
        self._schedule_name = schedule_name
        entry = coordinator.entry
        self._entry = entry
        self._attr_unique_id = f"{entry.data[CONF_DEVICE_ID]}_{schedule_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = build_schedule_device_info(
            entry, entry.data["host"], entry.data["port"], schedule_id, schedule_name
        )

    @property
    def available(self) -> bool:
        """Unavailable once the schedule is deleted on the phone (matches the poll entities)."""
        return (
            self._coordinator.last_update_success
            and self._coordinator.schedule(self._schedule_id) is not None
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to webhook readings for this entry."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_READING}_{self._entry.entry_id}",
                self._on_reading,
            )
        )

    @callback
    def _on_reading(self, reading: Reading) -> None:
        if not self._matches(reading):
            return
        self._apply(reading)
        self.async_write_ha_state()

    def _matches(self, reading: Reading) -> bool:
        if reading.schedule_id is not None:
            return reading.schedule_id == self._schedule_id
        # Defensive fallback for a payload without an id: match on name.
        return reading.schedule == self._schedule_name

    def _apply(self, reading: Reading) -> None:  # pragma: no cover - subclass
        raise NotImplementedError


def setup_schedule_entities(
    entry: ConfigEntry,
    coordinator: MobileSensorCoordinator,
    async_add_entities: AddEntitiesCallback,
    build: Callable[[dict[str, Any]], Iterable[Entity]],
) -> None:
    """Add per-schedule entities now and as schedules (or their sensors) change.

    ``build`` returns the entities a schedule should currently have for this platform; we add
    any whose ``unique_id`` we haven't added yet. That covers both a brand-new schedule and a
    *new sensor type added to an existing schedule* (its conditional entities appear on the next
    poll, no reload needed). Schedules that later disappear leave their entities behind as
    *unavailable* (see ``SchedulePollEntity.available`` / ``SchedulePushEntity.available``).
    """
    added: set[str] = set()

    @callback
    def _sync() -> None:
        new_entities: list[Entity] = []
        for sched in coordinator.schedules:
            if not sched.get("id"):
                continue
            for entity in build(sched):
                uid = entity.unique_id
                if uid is None or uid in added:
                    continue
                added.add(uid)
                new_entities.append(entity)
        if new_entities:
            async_add_entities(new_entities)

    _sync()
    entry.async_on_unload(coordinator.async_add_listener(_sync))
