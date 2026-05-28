"""Behavioural tests for the per-schedule GPS device tracker."""

from __future__ import annotations

from unittest.mock import MagicMock

from homeassistant.components.device_tracker import SourceType
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT
from homeassistant.core import HomeAssistant

from custom_components.mobilesensor import device_tracker
from custom_components.mobilesensor.const import (
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_MODEL,
    CONF_SW_VERSION,
    DOMAIN,
)
from custom_components.mobilesensor.device_tracker import MobileSensorTracker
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
        CONF_SW_VERSION: "0.4.0",
    }
    coordinator = MagicMock()
    coordinator.entry = entry
    return coordinator


def _reading(**kwargs) -> Reading:
    return Reading(
        text="",
        timestamp="2026-06-13T09:05:00Z",
        schedule="Lab Bench",
        schedule_id="bench",
        **kwargs,
    )


async def test_tracker_applies_full_location(hass: HomeAssistant) -> None:
    tracker = MobileSensorTracker(_coordinator(), "bench", "Lab Bench")

    location = {
        "lat": 37.7,
        "lon": -122.4,
        "alt": 14.2,
        "accuracy": 4,
        "speed": 1.5,
        "bearing": 90,
        "fixTime": "2026-06-13T09:05:00Z",
    }
    tracker._apply(_reading(location=location))

    assert tracker.latitude == 37.7
    assert tracker.longitude == -122.4
    assert tracker.location_accuracy == 4
    assert tracker.source_type is SourceType.GPS
    assert tracker.extra_state_attributes == {
        "alt": 14.2,
        "speed": 1.5,
        "bearing": 90,
        "fixTime": "2026-06-13T09:05:00Z",
    }


async def test_tracker_none_location_keeps_last_position(hass: HomeAssistant) -> None:
    tracker = MobileSensorTracker(_coordinator(), "bench", "Lab Bench")

    tracker._apply(_reading(location={"lat": 37.7, "lon": -122.4, "accuracy": 4}))
    assert tracker.latitude == 37.7
    assert tracker.longitude == -122.4

    # A reading that carried no location sensor must not clobber the fix.
    tracker._apply(_reading(location=None))
    assert tracker.latitude == 37.7
    assert tracker.longitude == -122.4
    assert tracker.location_accuracy == 4


async def test_tracker_ignores_reading_missing_lat_lon(hass: HomeAssistant) -> None:
    tracker = MobileSensorTracker(_coordinator(), "bench", "Lab Bench")

    tracker._apply(_reading(location={"lat": 37.7, "lon": -122.4}))
    assert tracker.latitude == 37.7

    # Missing lon → ignored, last fix retained.
    tracker._apply(_reading(location={"lat": 40.0}))
    assert tracker.latitude == 37.7
    assert tracker.longitude == -122.4

    # Missing lat → likewise ignored.
    tracker._apply(_reading(location={"lon": -100.0}))
    assert tracker.latitude == 37.7
    assert tracker.longitude == -122.4


async def test_tracker_unique_id(hass: HomeAssistant) -> None:
    tracker = MobileSensorTracker(_coordinator(), "bench", "Lab Bench")
    assert tracker.unique_id == "abc-123_bench_location"


async def test_async_setup_entry_only_builds_location_schedules(hass: HomeAssistant) -> None:
    coordinator = _coordinator()
    coordinator.schedules = [
        {
            "id": "bench",
            "name": "Lab Bench",
            "sensors": [{"type": "ocr"}, {"type": "location"}],
        },
        {
            "id": "garage",
            "name": "Garage Meter",
            "sensors": [{"type": "ocr"}],
        },
    ]
    # setup_schedule_entities registers a coordinator listener via entry.async_on_unload.
    coordinator.async_add_listener = MagicMock(return_value=lambda: None)

    entry = coordinator.entry
    entry.async_on_unload = MagicMock()

    runtime = MagicMock()
    runtime.coordinator = coordinator
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = runtime

    added: list = []

    def _capture(entities) -> None:
        added.extend(entities)

    await device_tracker.async_setup_entry(hass, entry, _capture)

    # Only the "bench" schedule carries a location sensor → exactly one tracker.
    assert len(added) == 1
    tracker = added[0]
    assert isinstance(tracker, MobileSensorTracker)
    assert tracker.unique_id == "abc-123_bench_location"
