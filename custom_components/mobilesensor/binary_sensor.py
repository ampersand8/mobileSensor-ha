"""Binary sensors: per-schedule capturing; device-global charging and rooted."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import MobileSensorPollEntity, SchedulePollEntity, setup_schedule_entities


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = hass.data[DOMAIN][entry.entry_id]
    coordinator = runtime.coordinator

    async_add_entities(
        [
            ChargingBinarySensor(coordinator),
            RootedBinarySensor(coordinator),
            DirectChargingBinarySensor(coordinator),
        ]
    )

    def build(schedule: dict[str, Any]) -> list[Entity]:
        sid = schedule["id"]
        name = schedule.get("name") or sid
        return [CapturingBinarySensor(coordinator, sid, name)]

    setup_schedule_entities(entry, coordinator, async_add_entities, build)


class CapturingBinarySensor(SchedulePollEntity, BinarySensorEntity):
    """Whether this schedule's capture loop is currently running."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, coordinator, schedule_id: str, schedule_name: str) -> None:
        super().__init__(coordinator, schedule_id, schedule_name, key="active")

    @property
    def is_on(self) -> bool | None:
        value = (self.schedule_data or {}).get("isActive")
        return bool(value) if value is not None else None


class ChargingBinarySensor(MobileSensorPollEntity, BinarySensorEntity):
    """Whether the phone is plugged in / charging."""

    _attr_device_class = BinarySensorDeviceClass.BATTERY_CHARGING

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, key="charging")

    @property
    def is_on(self) -> bool | None:
        battery = (self.coordinator.data or {}).get("battery") or {}
        value = battery.get("isCharging")
        return bool(value) if value is not None else None


class RootedBinarySensor(MobileSensorPollEntity, BinarySensorEntity):
    """Diagnostic — does the phone have root for direct sysfs charging control."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, key="rooted")

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data or {}
        value = data.get("isRooted")
        return bool(value) if value is not None else None


class DirectChargingBinarySensor(MobileSensorPollEntity, BinarySensorEntity):
    """Diagnostic — the rooted direct-sysfs charging controller's state.

    Tri-state: ``None`` (unknown) when the phone isn't rooted or direct-charging mode is off
    and the controller hasn't driven the sysfs node.
    """

    _attr_device_class = BinarySensorDeviceClass.BATTERY_CHARGING
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, key="direct_charging")

    @property
    def is_on(self) -> bool | None:
        value = (self.coordinator.data or {}).get("directChargingState")
        return bool(value) if value is not None else None
