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
from homeassistant.const import PERCENTAGE, UnitOfTime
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
    async_add_entities(
        [
            OcrTextSensor(coordinator),
            OcrValueSensor(coordinator),
            LastCaptureSensor(coordinator),
            BatterySensor(coordinator),
            CountdownSensor(coordinator),
        ]
    )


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
