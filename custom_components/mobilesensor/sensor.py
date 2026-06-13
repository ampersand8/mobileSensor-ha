"""Sensor entities for mobileSensor.

Device-global: phone battery (polled). Everything else is per-schedule — a schedule's OCR
text/value, last-capture timestamp, countdown, illuminance, Wi-Fi/Bluetooth scan counts and
three-axis hardware readings — created only for the sensors a schedule actually carries.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import LIGHT_LUX, PERCENTAGE, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import MobileSensorCoordinator
from .entity import (
    MobileSensorPollEntity,
    SchedulePollEntity,
    SchedulePushEntity,
    setup_schedule_entities,
)
from .webhook import Reading

_LOGGER = logging.getLogger(__name__)

_NUMBER_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")


def _extract_value(text: str) -> float | None:
    """Pull the first signed number out of an OCR string."""
    match = _NUMBER_RE.search(text)
    if not match:
        return None
    try:
        return float(match.group())
    except ValueError:
        return None


def _parse_hms_to_seconds(value: str | None) -> int | None:
    """Convert a 'HH:MM:SS' countdown string into total seconds."""
    if not value:
        return None
    parts = value.split(":")
    try:
        if len(parts) == 3:
            h, m, s = (int(p) for p in parts)
        elif len(parts) == 2:
            h = 0
            m, s = (int(p) for p in parts)
        else:
            return None
    except ValueError:
        return None
    return h * 3600 + m * 60 + s


def _parse_iso_timestamp(value: str | None) -> datetime | None:
    """Parse the ISO-8601 timestamp the phone emits."""
    if not value:
        return None
    try:
        # Python 3.11+ handles a trailing 'Z' in fromisoformat.
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def schedule_sensor_types(schedule: dict[str, Any]) -> set[str]:
    """The wire ``type`` discriminators of the sensors attached to a schedule."""
    return {s.get("type") for s in schedule.get("sensors", []) if isinstance(s, dict)}


# (reading field, native unit) for the three-axis hardware sensors.
TRIAXIAL_SENSORS: tuple[tuple[str, str], ...] = (
    ("gyroscope", "rad/s"),
    ("magnetometer", "µT"),
    ("accelerometer", "m/s²"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Register the device-global battery sensor and per-schedule sensors."""
    runtime = hass.data[DOMAIN][entry.entry_id]
    coordinator = runtime.coordinator

    async_add_entities([BatterySensor(coordinator)])

    def build(schedule: dict[str, Any]) -> list[Entity]:
        sid = schedule["id"]
        name = schedule.get("name") or sid
        types = schedule_sensor_types(schedule)
        entities: list[Entity] = [
            CountdownSensor(coordinator, sid, name),
            LastCaptureSensor(coordinator, sid, name),
        ]
        if "ocr" in types:
            entities.append(OcrTextSensor(coordinator, sid, name))
            entities.append(OcrValueSensor(coordinator, sid, name))
        if "light" in types:
            entities.append(IlluminanceSensor(coordinator, sid, name))
        if "wifi" in types:
            entities.append(WifiNetworkCountSensor(coordinator, sid, name))
        if "bluetooth" in types:
            entities.append(BluetoothDeviceCountSensor(coordinator, sid, name))
        for sensor_key, unit in TRIAXIAL_SENSORS:
            if sensor_key in types:
                entities.extend(
                    TriaxialAxisSensor(coordinator, sid, name, sensor_key, axis, unit)
                    for axis in ("x", "y", "z")
                )
        return entities

    setup_schedule_entities(entry, coordinator, async_add_entities, build)


# --- Per-schedule push (webhook-driven) ---


class OcrTextSensor(SchedulePushEntity, SensorEntity):
    """Raw OCR text from the most recent capture for this schedule."""

    def __init__(self, coordinator, schedule_id: str, schedule_name: str) -> None:
        super().__init__(coordinator, schedule_id, schedule_name, key="text")
        self._attr_native_value: str | None = None

    def _apply(self, reading: Reading) -> None:
        self._attr_native_value = reading.text


class OcrValueSensor(SchedulePushEntity, SensorEntity):
    """First numeric value extracted from the OCR text — useful for graphs."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, schedule_id: str, schedule_name: str) -> None:
        super().__init__(coordinator, schedule_id, schedule_name, key="value")
        self._attr_native_value: float | None = None

    def _apply(self, reading: Reading) -> None:
        self._attr_native_value = _extract_value(reading.text)


class LastCaptureSensor(SchedulePushEntity, SensorEntity):
    """Timestamp of the most recent reading this schedule pushed."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator, schedule_id: str, schedule_name: str) -> None:
        super().__init__(coordinator, schedule_id, schedule_name, key="last_capture")
        self._attr_native_value: datetime | None = None

    def _apply(self, reading: Reading) -> None:
        self._attr_native_value = _parse_iso_timestamp(reading.timestamp)


class IlluminanceSensor(SchedulePushEntity, SensorEntity):
    """Ambient light (lux) from the phone's light sensor."""

    _attr_device_class = SensorDeviceClass.ILLUMINANCE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = LIGHT_LUX

    def __init__(self, coordinator, schedule_id: str, schedule_name: str) -> None:
        super().__init__(coordinator, schedule_id, schedule_name, key="illuminance")
        self._attr_native_value: float | None = None

    def _apply(self, reading: Reading) -> None:
        if reading.light is not None:
            self._attr_native_value = reading.light


class _ScanCountSensor(SchedulePushEntity, SensorEntity):
    """Count-as-state scan sensor with the full result list as an attribute."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self, coordinator, schedule_id: str, schedule_name: str, key: str, attribute: str
    ) -> None:
        super().__init__(coordinator, schedule_id, schedule_name, key=key)
        self._attribute = attribute
        self._attr_native_value: int | None = None
        self._attr_extra_state_attributes: dict = {}

    def _apply_items(self, items: list[dict] | None) -> None:
        if items is not None:
            self._attr_native_value = len(items)
            self._attr_extra_state_attributes = {self._attribute: items}


class WifiNetworkCountSensor(_ScanCountSensor):
    """Number of Wi-Fi networks the last scan saw; the networks ride as an attribute."""

    _attr_icon = "mdi:wifi"

    def __init__(self, coordinator, schedule_id: str, schedule_name: str) -> None:
        super().__init__(
            coordinator, schedule_id, schedule_name, key="wifi_networks", attribute="networks"
        )

    def _apply(self, reading: Reading) -> None:
        self._apply_items(reading.wifi)


class BluetoothDeviceCountSensor(_ScanCountSensor):
    """Number of BLE devices the last scan saw; the devices ride as an attribute."""

    _attr_icon = "mdi:bluetooth"

    def __init__(self, coordinator, schedule_id: str, schedule_name: str) -> None:
        super().__init__(
            coordinator, schedule_id, schedule_name, key="bluetooth_devices", attribute="devices"
        )

    def _apply(self, reading: Reading) -> None:
        self._apply_items(reading.bluetooth)


class TriaxialAxisSensor(SchedulePushEntity, SensorEntity):
    """One axis (x/y/z) of a three-axis hardware sensor — graphable per axis."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator,
        schedule_id: str,
        schedule_name: str,
        sensor_key: str,
        axis: str,
        unit: str,
    ) -> None:
        super().__init__(coordinator, schedule_id, schedule_name, key=f"{sensor_key}_{axis}")
        self._sensor_key = sensor_key
        self._axis = axis
        self._attr_native_unit_of_measurement = unit
        self._attr_native_value: float | None = None

    def _apply(self, reading: Reading) -> None:
        data = getattr(reading, self._sensor_key)
        if not isinstance(data, dict):
            return
        value = data.get(self._axis)
        if isinstance(value, int | float) and not isinstance(value, bool):
            self._attr_native_value = float(value)


# --- Per-schedule poll (coordinator-driven) ---


class CountdownSensor(SchedulePollEntity, SensorEntity):
    """Seconds until this schedule's next capture."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS

    def __init__(self, coordinator, schedule_id: str, schedule_name: str) -> None:
        super().__init__(coordinator, schedule_id, schedule_name, key="countdown")

    @property
    def native_value(self) -> int | None:
        return _parse_hms_to_seconds((self.schedule_data or {}).get("countdown"))


# --- Device-global poll (coordinator-driven) ---


class BatterySensor(MobileSensorPollEntity, SensorEntity):
    """Phone battery percentage from /api/state."""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(self, coordinator: MobileSensorCoordinator) -> None:
        super().__init__(coordinator, key="battery")

    @property
    def native_value(self) -> int | None:
        battery = (self.coordinator.data or {}).get("battery") or {}
        level = battery.get("level")
        return int(level) if isinstance(level, (int, float)) else None
