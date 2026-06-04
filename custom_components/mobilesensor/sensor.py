"""Sensor entities for mobileSensor — push (webhook) and poll (coordinator)."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import LIGHT_LUX, PERCENTAGE, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import MobileSensorPollEntity, MobileSensorPushEntity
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


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Register sensor entities for a mobileSensor device."""
    runtime = hass.data[DOMAIN][entry.entry_id]
    coordinator = runtime.coordinator
    entities: list[SensorEntity] = [
        OcrTextSensor(coordinator),
        OcrValueSensor(coordinator),
        LastCaptureSensor(coordinator),
        BatterySensor(coordinator),
        CountdownSensor(coordinator),
        IlluminanceSensor(coordinator),
        WifiNetworkCountSensor(coordinator),
        BluetoothDeviceCountSensor(coordinator),
    ]
    for sensor_key, unit in TRIAXIAL_SENSORS:
        entities.extend(
            TriaxialAxisSensor(coordinator, sensor_key, axis, unit) for axis in ("x", "y", "z")
        )
    async_add_entities(entities)


# --- Push (webhook-driven) ---


class _PushReadingSensor(MobileSensorPushEntity, SensorEntity):
    """Shared scaffolding for entities updated by webhook readings."""

    def _handle_reading(self, reading: Reading) -> None:
        self._apply(reading)
        self.async_write_ha_state()

    def _apply(self, reading: Reading) -> None:  # pragma: no cover - subclass
        raise NotImplementedError


class OcrTextSensor(_PushReadingSensor):
    """Raw OCR text from the most recent capture."""

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, key="text")
        self._attr_native_value: str | None = None

    def _apply(self, reading: Reading) -> None:
        self._attr_native_value = reading.text


class OcrValueSensor(_PushReadingSensor):
    """First numeric value extracted from the OCR text — useful for graphs."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, key="value")
        self._attr_native_value: float | None = None

    def _apply(self, reading: Reading) -> None:
        self._attr_native_value = _extract_value(reading.text)


class LastCaptureSensor(_PushReadingSensor):
    """Timestamp of the most recent reading the phone pushed."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, key="last_capture")
        self._attr_native_value: datetime | None = None

    def _apply(self, reading: Reading) -> None:
        self._attr_native_value = _parse_iso_timestamp(reading.timestamp)


class IlluminanceSensor(_PushReadingSensor):
    """Ambient light (lux) from the phone's light sensor."""

    _attr_device_class = SensorDeviceClass.ILLUMINANCE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = LIGHT_LUX

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, key="illuminance")
        self._attr_native_value: float | None = None

    def _apply(self, reading: Reading) -> None:
        if reading.light is not None:
            self._attr_native_value = reading.light


class _ScanCountSensor(_PushReadingSensor):
    """Count-as-state scan sensor with the full result list as an attribute."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, key: str, attribute: str) -> None:
        super().__init__(coordinator, key=key)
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

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, key="wifi_networks", attribute="networks")

    def _apply(self, reading: Reading) -> None:
        self._apply_items(reading.wifi)


class BluetoothDeviceCountSensor(_ScanCountSensor):
    """Number of BLE devices the last scan saw; the devices ride as an attribute."""

    _attr_icon = "mdi:bluetooth"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, key="bluetooth_devices", attribute="devices")

    def _apply(self, reading: Reading) -> None:
        self._apply_items(reading.bluetooth)


# (reading field, native unit) for the three-axis hardware sensors.
TRIAXIAL_SENSORS: tuple[tuple[str, str], ...] = (
    ("gyroscope", "rad/s"),
    ("magnetometer", "µT"),
    ("accelerometer", "m/s²"),
)


class TriaxialAxisSensor(_PushReadingSensor):
    """One axis (x/y/z) of a three-axis hardware sensor — graphable per axis."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, sensor_key: str, axis: str, unit: str) -> None:
        super().__init__(coordinator, key=f"{sensor_key}_{axis}")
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


# --- Poll (coordinator-driven) ---


class BatterySensor(MobileSensorPollEntity, SensorEntity):
    """Phone battery percentage from /api/state."""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, key="battery")

    @property
    def native_value(self) -> int | None:
        battery = (self.coordinator.data or {}).get("battery") or {}
        level = battery.get("level")
        return int(level) if isinstance(level, (int, float)) else None


class CountdownSensor(MobileSensorPollEntity, SensorEntity):
    """Seconds until the next scheduled capture."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, key="countdown")

    @property
    def native_value(self) -> int | None:
        return _parse_hms_to_seconds((self.coordinator.data or {}).get("countdown"))
