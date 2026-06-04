"""Behavioural tests for the webhook-driven (push) sensor entities."""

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


def _coordinator() -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "e1"
    entry.title = "Pixel 7"
    entry.data = {
        CONF_HOST: "192.168.1.5",
        CONF_PORT: 8080,
        CONF_PASSWORD: "",
        CONF_DEVICE_ID: "abc-123",
        CONF_DEVICE_NAME: "Pixel 7",
        CONF_MODEL: "Pixel 7",
        CONF_SW_VERSION: "0.3.0",
    }
    coordinator = MagicMock()
    coordinator.entry = entry
    return coordinator


def _reading(**kwargs) -> Reading:
    return Reading(text="", timestamp="2026-06-04T10:00:00Z", schedule="S", **kwargs)


async def test_illuminance_sensor_tracks_light(hass: HomeAssistant) -> None:
    sensor = IlluminanceSensor(_coordinator())

    sensor._apply(_reading(light=412.0))
    assert sensor.native_value == 412.0

    # A reading without light must not clobber the last value.
    sensor._apply(_reading())
    assert sensor.native_value == 412.0


async def test_wifi_count_sensor_counts_and_exposes_networks(hass: HomeAssistant) -> None:
    sensor = WifiNetworkCountSensor(_coordinator())
    networks = [
        {"ssid": "Home-5G", "bssid": "a4:2b", "rssi": -52, "frequency": 5240},
        {"ssid": "Cafe", "bssid": "10:20", "rssi": -78, "frequency": 2412},
    ]

    sensor._apply(_reading(wifi=networks))
    assert sensor.native_value == 2
    assert sensor.extra_state_attributes == {"networks": networks}

    # Empty list = scanned, found none → count drops to 0.
    sensor._apply(_reading(wifi=[]))
    assert sensor.native_value == 0
    assert sensor.extra_state_attributes == {"networks": []}

    # Absent sensor → keep the last state.
    sensor._apply(_reading())
    assert sensor.native_value == 0


async def test_bluetooth_count_sensor_counts_and_exposes_devices(hass: HomeAssistant) -> None:
    sensor = BluetoothDeviceCountSensor(_coordinator())
    devices = [{"name": "Mi Band", "address": "C8:00", "rssi": -71}]

    sensor._apply(_reading(bluetooth=devices))
    assert sensor.native_value == 1
    assert sensor.extra_state_attributes == {"devices": devices}


async def test_triaxial_axis_sensor_reads_its_axis_only(hass: HomeAssistant) -> None:
    coordinator = _coordinator()
    x = TriaxialAxisSensor(coordinator, "accelerometer", "x", "m/s²")
    z = TriaxialAxisSensor(coordinator, "accelerometer", "z", "m/s²")

    reading = _reading(accelerometer={"x": 0.02, "y": 0.01, "z": 9.79})
    x._apply(reading)
    z._apply(reading)

    assert x.native_value == 0.02
    assert z.native_value == 9.79
    assert x.unique_id == "abc-123_accelerometer_x"
    assert x.native_unit_of_measurement == "m/s²"


async def test_triaxial_axis_sensor_ignores_other_sensors_and_bad_values(
    hass: HomeAssistant,
) -> None:
    sensor = TriaxialAxisSensor(_coordinator(), "gyroscope", "x", "rad/s")

    sensor._apply(_reading(gyroscope={"x": 0.5, "y": 0.0, "z": 0.0}))
    assert sensor.native_value == 0.5

    # A reading carrying only the magnetometer must not touch a gyroscope entity.
    sensor._apply(_reading(magnetometer={"x": 9.0, "y": 9.0, "z": 9.0}))
    assert sensor.native_value == 0.5

    # Mistyped axis values are ignored.
    sensor._apply(_reading(gyroscope={"x": "fast", "y": 0.0, "z": 0.0}))
    assert sensor.native_value == 0.5
