"""Device tracker: per-schedule GPS location pushed by the phone's location sensor."""

from __future__ import annotations

from typing import Any

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import SchedulePushEntity, setup_schedule_entities
from .sensor import schedule_sensor_types
from .webhook import Reading


def _coerce_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = hass.data[DOMAIN][entry.entry_id]
    coordinator = runtime.coordinator

    def build(schedule: dict[str, Any]) -> list[Entity]:
        if "location" not in schedule_sensor_types(schedule):
            return []
        sid = schedule["id"]
        name = schedule.get("name") or sid
        return [MobileSensorTracker(coordinator, sid, name)]

    setup_schedule_entities(entry, coordinator, async_add_entities, build)


class MobileSensorTracker(SchedulePushEntity, TrackerEntity):
    """A GPS tracker fed by a schedule's location captures."""

    _attr_icon = "mdi:map-marker"

    def __init__(self, coordinator, schedule_id: str, schedule_name: str) -> None:
        super().__init__(coordinator, schedule_id, schedule_name, key="location")
        # Feed HA's inherited cached_property GPS attributes rather than overriding them.
        self._attr_latitude: float | None = None
        self._attr_longitude: float | None = None
        self._attr_location_accuracy: int = 0
        self._attr_extra_state_attributes: dict[str, Any] = {}

    @property
    def source_type(self) -> SourceType:
        return SourceType.GPS

    def _apply(self, reading: Reading) -> None:
        loc = reading.location
        if not isinstance(loc, dict):
            return
        lat = _coerce_float(loc.get("lat"))
        lon = _coerce_float(loc.get("lon"))
        if lat is None or lon is None:
            return
        self._attr_latitude = lat
        self._attr_longitude = lon
        accuracy = _coerce_float(loc.get("accuracy"))
        self._attr_location_accuracy = int(accuracy) if accuracy is not None else 0
        self._attr_extra_state_attributes = {
            key: loc[key] for key in ("alt", "speed", "bearing", "fixTime") if key in loc
        }
