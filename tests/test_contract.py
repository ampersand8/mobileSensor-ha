"""Cross-repo contract test: the app's real serialized output → HA's real code.

The golden fixtures in ``tests/contract/`` are produced by the mobileSensor app's actual
kotlinx-serialization encoders (generated and locked by the app's ``HaContractFixturesTest``).
Here we push those exact bytes through the integration's real client parser, coordinator merge,
webhook envelope parser, and entity value extraction — so any drift on either side fails a test:

* the app changes a key/shape  → the app's ``HaContractFixturesTest`` regenerates the fixtures,
  and the new bytes flow here; an assertion that named the old shape breaks, and
* the integration misreads a field → the assertion on the entity value breaks.

This is the "include mobileSensor in mobileSensor-ha" direction of the contract lock.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

from aiohttp import ClientSession
from aioresponses import aioresponses
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT
from homeassistant.core import HomeAssistant

from custom_components.mobilesensor.api import DeviceInfo, MobileSensorApi
from custom_components.mobilesensor.binary_sensor import (
    CapturingBinarySensor,
    ChargingBinarySensor,
    RootedBinarySensor,
)
from custom_components.mobilesensor.const import (
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_MODEL,
    CONF_SW_VERSION,
    CONF_WEBHOOK_ID,
)
from custom_components.mobilesensor.coordinator import MobileSensorCoordinator
from custom_components.mobilesensor.device_tracker import MobileSensorTracker
from custom_components.mobilesensor.image import MobileSensorImage
from custom_components.mobilesensor.sensor import (
    BatterySensor,
    BluetoothDeviceCountSensor,
    CountdownSensor,
    IlluminanceSensor,
    LastCaptureSensor,
    OcrTextSensor,
    OcrValueSensor,
    TriaxialAxisSensor,
    WifiNetworkCountSensor,
    schedule_sensor_types,
)
from custom_components.mobilesensor.switch import FlashSwitch, ScheduleEnabledSwitch
from custom_components.mobilesensor.webhook import _parse_envelope

CONTRACT_DIR = Path(__file__).parent / "contract"


def _load(name: str) -> dict | list:
    return json.loads((CONTRACT_DIR / name).read_text())


def _entry() -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "e1"
    entry.title = "Pixel 7"
    entry.data = {
        CONF_HOST: "192.168.1.5",
        CONF_PORT: 8080,
        CONF_PASSWORD: "",
        CONF_DEVICE_ID: "phone-abc",
        CONF_DEVICE_NAME: "Pixel 7",
        CONF_MODEL: "Pixel 7",
        CONF_SW_VERSION: "2.0",
        CONF_WEBHOOK_ID: "whid",
    }
    return entry


async def _coordinator_from_fixtures(hass: HomeAssistant) -> MobileSensorCoordinator:
    """Drive the REAL coordinator against the device/state + schedules fixtures."""
    api = MagicMock()
    api.get_state = AsyncMock(return_value=_load("state.json"))
    api.get_schedules = AsyncMock(return_value=_load("schedules.json"))
    coordinator = MobileSensorCoordinator(hass, api, _entry())
    coordinator.data = await coordinator._async_update_data()
    return coordinator


# --- The device fixture flows through the real client parser ---


async def test_device_fixture_parses_through_the_client() -> None:
    async with ClientSession() as session:
        api = MobileSensorApi("phone", 8080, None, session)
        with aioresponses() as m:
            m.get("http://phone:8080/api/device", payload=_load("device.json"))
            assert await api.get_device() == DeviceInfo(
                device_id="phone-abc",
                device_name="Pixel 7",
                model="Pixel 7",
                sw_version="2.0",
            )


# --- state.json + schedules.json flow through the real coordinator + poll entities ---


async def test_state_and_schedules_fixtures_merge_in_the_coordinator(hass: HomeAssistant) -> None:
    coordinator = await _coordinator_from_fixtures(hass)
    data = coordinator.data

    assert data["battery"]["level"] == 85
    assert data["isRooted"] is False
    assert data["torchOn"] is True
    assert data["directChargingState"] is None
    assert {s["id"] for s in data["schedules"]} == {"garage", "bench"}
    assert coordinator.schedule("bench")["name"] == "Lab Bench"


async def test_device_global_poll_entities_read_the_state_fixture(hass: HomeAssistant) -> None:
    coordinator = await _coordinator_from_fixtures(hass)

    assert BatterySensor(coordinator).native_value == 85
    assert ChargingBinarySensor(coordinator).is_on is True
    assert RootedBinarySensor(coordinator).is_on is False
    assert FlashSwitch(coordinator).is_on is True


async def test_per_schedule_poll_entities_read_the_schedule_fixture(hass: HomeAssistant) -> None:
    coordinator = await _coordinator_from_fixtures(hass)

    countdown = CountdownSensor(coordinator, "bench", "Lab Bench")
    assert countdown.native_value == 20  # "00:00:20"

    assert CapturingBinarySensor(coordinator, "bench", "Lab Bench").is_on is True
    assert ScheduleEnabledSwitch(coordinator, "bench", "Lab Bench").is_on is True

    # The "garage" schedule has its own, distinct runtime.
    assert CountdownSensor(coordinator, "garage", "Garage Meter").native_value == 270  # "00:04:30"


async def test_schedule_fixture_drives_the_right_entity_set() -> None:
    schedules = {s["id"]: s for s in _load("schedules.json")}

    # Garage is OCR-only; Lab Bench carries every sensor type, including location.
    assert schedule_sensor_types(schedules["garage"]) == {"ocr"}
    assert schedule_sensor_types(schedules["bench"]) == {
        "ocr",
        "location",
        "wifi",
        "bluetooth",
        "light",
        "gyroscope",
        "magnetometer",
        "accelerometer",
        "camera",
    }


# --- The capture envelopes flow through the real webhook parser + push entities ---


async def test_full_envelope_fixture_drives_every_push_entity(hass: HomeAssistant) -> None:
    coordinator = await _coordinator_from_fixtures(hass)
    reading = _parse_envelope(_load("envelope_full.json"))
    assert reading is not None
    assert reading.schedule == "Lab Bench"
    assert reading.schedule_id == "bench"

    def apply(entity):
        entity._apply(reading)
        return entity

    assert apply(OcrTextSensor(coordinator, "bench", "Lab Bench")).native_value == "42.7"
    assert apply(OcrValueSensor(coordinator, "bench", "Lab Bench")).native_value == 42.7
    assert apply(IlluminanceSensor(coordinator, "bench", "Lab Bench")).native_value == 412.0
    assert apply(LastCaptureSensor(coordinator, "bench", "Lab Bench")).native_value is not None

    wifi = apply(WifiNetworkCountSensor(coordinator, "bench", "Lab Bench"))
    assert wifi.native_value == 2
    assert wifi.extra_state_attributes["networks"][0]["ssid"] == "Home-5G"

    bt = apply(BluetoothDeviceCountSensor(coordinator, "bench", "Lab Bench"))
    assert bt.native_value == 2
    # The second BLE device carried no name — the app omits the key entirely.
    assert "name" not in bt.extra_state_attributes["devices"][1]

    accel_x = TriaxialAxisSensor(coordinator, "bench", "Lab Bench", "accelerometer", "x", "m/s²")
    assert apply(accel_x).native_value == 0.02
    gyro_z = TriaxialAxisSensor(coordinator, "bench", "Lab Bench", "gyroscope", "z", "rad/s")
    assert apply(gyro_z).native_value == 0.3


async def test_full_envelope_fixture_drives_the_location_tracker(hass: HomeAssistant) -> None:
    coordinator = await _coordinator_from_fixtures(hass)
    reading = _parse_envelope(_load("envelope_full.json"))

    tracker = MobileSensorTracker(coordinator, "bench", "Lab Bench")
    tracker._apply(reading)

    assert tracker.latitude == 37.77491
    assert tracker.longitude == -122.41942
    assert tracker.location_accuracy == 4
    assert tracker.extra_state_attributes["fixTime"] == "2026-06-13T09:05:00Z"
    assert tracker.extra_state_attributes["bearing"] == 90.0
    assert tracker.unique_id == "phone-abc_bench_location"


async def test_full_envelope_fixture_drives_the_camera_image(hass: HomeAssistant) -> None:
    coordinator = await _coordinator_from_fixtures(hass)
    reading = _parse_envelope(_load("envelope_full.json"))

    image = MobileSensorImage(hass, coordinator, "bench", "Lab Bench")
    image._apply(reading)

    # The app's fixture encodes a tiny SOI+EOI JPEG ("/9j/2Q==").
    assert await image.async_image() == bytes([0xFF, 0xD8, 0xFF, 0xD9])
    assert image.content_type == "image/jpeg"
    assert image.image_last_updated is not None
    assert image.unique_id == "phone-abc_bench_snapshot"


async def test_ocr_envelope_fixture_drives_the_ocr_sensors(hass: HomeAssistant) -> None:
    coordinator = await _coordinator_from_fixtures(hass)
    reading = _parse_envelope(_load("envelope_ocr.json"))
    assert reading is not None
    assert reading.schedule_id == "garage"

    text = OcrTextSensor(coordinator, "garage", "Garage Meter")
    text._apply(reading)
    assert text.native_value == "42.7"

    value = OcrValueSensor(coordinator, "garage", "Garage Meter")
    value._apply(reading)
    assert value.native_value == 42.7


async def test_push_entities_attribute_readings_by_schedule_id(hass: HomeAssistant) -> None:
    """A bench entity must ignore a reading the garage schedule pushed (and vice versa)."""
    coordinator = await _coordinator_from_fixtures(hass)
    bench_reading = _parse_envelope(_load("envelope_full.json"))
    garage_reading = _parse_envelope(_load("envelope_ocr.json"))

    sensor = OcrTextSensor(coordinator, "bench", "Lab Bench")
    sensor.async_write_ha_state = MagicMock()

    # Garage's reading (schedule_id "garage") must not touch the bench sensor.
    sensor._on_reading(garage_reading)
    assert sensor.native_value is None

    # Bench's own reading applies.
    sensor._on_reading(bench_reading)
    assert sensor.native_value == "42.7"
