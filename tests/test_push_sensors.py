"""Behavioural tests for the per-schedule webhook-driven (push) sensor entities."""

from __future__ import annotations

from unittest.mock import MagicMock

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT
from homeassistant.core import HomeAssistant

from custom_components.mobilesensor.const import (
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_MODEL,
    CONF_SW_VERSION,
)
from custom_components.mobilesensor.sensor import (
    BluetoothDeviceCountSensor,
    IlluminanceSensor,
    TriaxialAxisSensor,
    WifiNetworkCountSensor,
)
from custom_components.mobilesensor.webhook import Reading

SCHEDULE_ID = "bench"
SCHEDULE_NAME = "Lab Bench"
DEVICE_ID = "abc-123"


def _coordinator() -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "e1"
    entry.title = "Pixel 7"
    entry.data = {
        CONF_HOST: "192.168.1.5",
        CONF_PORT: 8080,
        CONF_PASSWORD: "",
        CONF_DEVICE_ID: DEVICE_ID,
        CONF_DEVICE_NAME: "Pixel 7",
        CONF_MODEL: "Pixel 7",
        CONF_SW_VERSION: "0.3.0",
    }
    coordinator = MagicMock()
    coordinator.entry = entry
    return coordinator


def _reading(**kwargs) -> Reading:
    """A reading attributed to the bench schedule (id + name) by default."""
    kwargs.setdefault("schedule", SCHEDULE_NAME)
    kwargs.setdefault("schedule_id", SCHEDULE_ID)
    return Reading(text="", timestamp="2026-06-04T10:00:00Z", **kwargs)


async def test_illuminance_sensor_tracks_light(hass: HomeAssistant) -> None:
    sensor = IlluminanceSensor(_coordinator(), SCHEDULE_ID, SCHEDULE_NAME)

    sensor._apply(_reading(light=412.0))
    assert sensor.native_value == 412.0
    assert sensor.unique_id == f"{DEVICE_ID}_{SCHEDULE_ID}_illuminance"

    # A reading without light must not clobber the last value.
    sensor._apply(_reading())
    assert sensor.native_value == 412.0


async def test_wifi_count_sensor_counts_and_exposes_networks(hass: HomeAssistant) -> None:
    sensor = WifiNetworkCountSensor(_coordinator(), SCHEDULE_ID, SCHEDULE_NAME)
    networks = [
        {"ssid": "Home-5G", "bssid": "a4:2b", "rssi": -52, "frequency": 5240},
        {"ssid": "Cafe", "bssid": "10:20", "rssi": -78, "frequency": 2412},
    ]

    sensor._apply(_reading(wifi=networks))
    assert sensor.native_value == 2
    assert sensor.extra_state_attributes == {"networks": networks}
    assert sensor.unique_id == f"{DEVICE_ID}_{SCHEDULE_ID}_wifi_networks"

    # Empty list = scanned, found none → count drops to 0.
    sensor._apply(_reading(wifi=[]))
    assert sensor.native_value == 0
    assert sensor.extra_state_attributes == {"networks": []}

    # Absent sensor → keep the last state.
    sensor._apply(_reading())
    assert sensor.native_value == 0


async def test_bluetooth_count_sensor_counts_and_exposes_devices(hass: HomeAssistant) -> None:
    sensor = BluetoothDeviceCountSensor(_coordinator(), SCHEDULE_ID, SCHEDULE_NAME)
    devices = [{"name": "Mi Band", "address": "C8:00", "rssi": -71}]

    sensor._apply(_reading(bluetooth=devices))
    assert sensor.native_value == 1
    assert sensor.extra_state_attributes == {"devices": devices}
    assert sensor.unique_id == f"{DEVICE_ID}_{SCHEDULE_ID}_bluetooth_devices"

    # Empty list = scanned, found none → count drops to 0.
    sensor._apply(_reading(bluetooth=[]))
    assert sensor.native_value == 0
    assert sensor.extra_state_attributes == {"devices": []}

    # Absent sensor → keep the last state.
    sensor._apply(_reading())
    assert sensor.native_value == 0


async def test_triaxial_axis_sensor_reads_its_axis_only(hass: HomeAssistant) -> None:
    coordinator = _coordinator()
    x = TriaxialAxisSensor(coordinator, SCHEDULE_ID, SCHEDULE_NAME, "accelerometer", "x", "m/s²")
    z = TriaxialAxisSensor(coordinator, SCHEDULE_ID, SCHEDULE_NAME, "accelerometer", "z", "m/s²")

    reading = _reading(accelerometer={"x": 0.02, "y": 0.01, "z": 9.79})
    x._apply(reading)
    z._apply(reading)

    assert x.native_value == 0.02
    assert z.native_value == 9.79
    # The schedule id is now part of the unique_id.
    assert x.unique_id == f"{DEVICE_ID}_{SCHEDULE_ID}_accelerometer_x"
    assert z.unique_id == f"{DEVICE_ID}_{SCHEDULE_ID}_accelerometer_z"
    assert x.native_unit_of_measurement == "m/s²"


async def test_triaxial_axis_sensor_ignores_other_sensors_and_bad_values(
    hass: HomeAssistant,
) -> None:
    sensor = TriaxialAxisSensor(
        _coordinator(), SCHEDULE_ID, SCHEDULE_NAME, "gyroscope", "x", "rad/s"
    )

    sensor._apply(_reading(gyroscope={"x": 0.5, "y": 0.0, "z": 0.0}))
    assert sensor.native_value == 0.5

    # A reading carrying only the magnetometer must not touch a gyroscope entity.
    sensor._apply(_reading(magnetometer={"x": 9.0, "y": 9.0, "z": 9.0}))
    assert sensor.native_value == 0.5

    # Mistyped axis values are ignored.
    sensor._apply(_reading(gyroscope={"x": "fast", "y": 0.0, "z": 0.0}))
    assert sensor.native_value == 0.5


async def test_on_reading_filters_by_schedule_id(hass: HomeAssistant) -> None:
    """SchedulePushEntity._on_reading applies only readings for its own schedule."""
    sensor = IlluminanceSensor(_coordinator(), SCHEDULE_ID, SCHEDULE_NAME)
    # _on_reading calls async_write_ha_state(); stub it so we don't need a live hass.
    sensor.async_write_ha_state = MagicMock()

    # A matching reading (schedule_id == "bench") is applied.
    sensor._on_reading(_reading(light=300.0))
    assert sensor.native_value == 300.0
    assert sensor.async_write_ha_state.call_count == 1

    # A reading for a different schedule id must NOT change the value.
    other = Reading(
        text="",
        timestamp="2026-06-04T10:05:00Z",
        schedule="Garage Meter",
        schedule_id="garage",
        light=999.0,
    )
    sensor._on_reading(other)
    assert sensor.native_value == 300.0
    # Filtered out → no extra state write.
    assert sensor.async_write_ha_state.call_count == 1
