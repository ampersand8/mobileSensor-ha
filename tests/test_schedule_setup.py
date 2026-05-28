"""Regression tests for per-schedule entity lifecycle + endpoint-pointing + diagnostics.

Covers review findings F1 (entities for sensor types added after first sight), F2 (push entities
go unavailable when a schedule is deleted), F3 (_should_point only re-points stale URLs of our own
webhook id), and F5 (the direct-charging diagnostic).
"""

from __future__ import annotations

from collections.abc import Callable
from unittest.mock import MagicMock

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT

from custom_components.mobilesensor import _should_point
from custom_components.mobilesensor.binary_sensor import DirectChargingBinarySensor
from custom_components.mobilesensor.const import (
    APP_DEFAULT_ENDPOINT,
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_MODEL,
    CONF_SW_VERSION,
)
from custom_components.mobilesensor.entity import setup_schedule_entities
from custom_components.mobilesensor.sensor import (
    CountdownSensor,
    OcrTextSensor,
    WifiNetworkCountSensor,
    schedule_sensor_types,
)
from custom_components.mobilesensor.webhook import Reading

WEBHOOK_URL = "http://homeassistant.local:8123/api/webhook/whid"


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
    }
    return entry


def _coordinator(schedules: list[dict]) -> MagicMock:
    coordinator = MagicMock()
    coordinator.entry = _entry()
    coordinator.last_update_success = True
    coordinator.schedules = schedules
    coordinator.schedule = lambda sid: next(
        (s for s in coordinator.schedules if s.get("id") == sid), None
    )
    coordinator._listeners = []
    coordinator.async_add_listener = lambda cb, *a, **k: (
        coordinator._listeners.append(cb) or (lambda: None)
    )
    return coordinator


def _wifi_aware_build(coordinator) -> Callable[[dict], list]:
    """A platform-like builder: always a countdown, plus a wifi sensor when present."""

    def build(sched: dict) -> list:
        sid = sched["id"]
        name = sched.get("name") or sid
        entities: list = [CountdownSensor(coordinator, sid, name)]
        if "wifi" in schedule_sensor_types(sched):
            entities.append(WifiNetworkCountSensor(coordinator, sid, name))
        return entities

    return build


# --- F1: entities appear for sensor types added to an existing schedule ---


def test_new_schedule_and_later_added_sensor_type_both_get_entities() -> None:
    schedules = [{"id": "s1", "name": "Bench", "sensors": [{"type": "ocr"}]}]
    coordinator = _coordinator(schedules)
    added: list = []
    entry = _entry()

    setup_schedule_entities(entry, coordinator, added.extend, _wifi_aware_build(coordinator))

    # First sight: only the countdown (no wifi sensor yet).
    assert [type(e).__name__ for e in added] == ["CountdownSensor"]

    # The user adds a Wi-Fi sensor to the SAME schedule; next poll fires the listener.
    schedules[0]["sensors"].append({"type": "wifi"})
    coordinator._listeners[0]()

    assert [type(e).__name__ for e in added] == ["CountdownSensor", "WifiNetworkCountSensor"]
    # Idempotent: another poll with no change adds nothing.
    coordinator._listeners[0]()
    assert len(added) == 2


def test_brand_new_schedule_gets_entities_on_a_later_poll() -> None:
    schedules: list[dict] = [{"id": "s1", "name": "Bench", "sensors": [{"type": "wifi"}]}]
    coordinator = _coordinator(schedules)
    added: list = []
    setup_schedule_entities(_entry(), coordinator, added.extend, _wifi_aware_build(coordinator))
    assert {e.unique_id for e in added} == {"phone-abc_s1_countdown", "phone-abc_s1_wifi_networks"}

    schedules.append({"id": "s2", "name": "Garage", "sensors": [{"type": "ocr"}]})
    coordinator._listeners[0]()
    assert "phone-abc_s2_countdown" in {e.unique_id for e in added}


# --- F2: a deleted schedule's push entities go unavailable ---


def test_push_entity_becomes_unavailable_when_schedule_deleted() -> None:
    schedules = [{"id": "s1", "name": "Bench", "sensors": [{"type": "ocr"}]}]
    coordinator = _coordinator(schedules)
    sensor = OcrTextSensor(coordinator, "s1", "Bench")
    sensor._apply(Reading(text="42.7", timestamp="t", schedule="Bench", schedule_id="s1"))

    assert sensor.available is True
    assert sensor.native_value == "42.7"

    # The schedule is deleted on the phone — the next poll no longer lists it.
    coordinator.schedules = []
    assert sensor.available is False

    # A failed poll also makes it unavailable.
    coordinator.schedules = schedules
    coordinator.last_update_success = False
    assert sensor.available is False


# --- F3: endpoint auto-pointing only touches the right endpoints ---


def test_should_point_only_repoints_safe_endpoints() -> None:
    # Already pointed exactly at us → no-op.
    assert _should_point(WEBHOOK_URL, WEBHOOK_URL, "whid") is False
    # Blank / factory default → point.
    assert _should_point("", WEBHOOK_URL, "whid") is True
    assert _should_point(APP_DEFAULT_ENDPOINT, WEBHOOK_URL, "whid") is True
    # Stale URL for THIS webhook id (host moved) → re-point.
    assert _should_point("http://10.0.0.9:8123/api/webhook/whid", WEBHOOK_URL, "whid") is True
    # This HA's external URL for the same id is also re-pointed to internal (same id).
    assert _should_point("https://x.ui.nabu.casa/api/webhook/whid", WEBHOOK_URL, "whid") is True
    # A DIFFERENT webhook id (a different HA, or a deliberate target) → left alone.
    assert _should_point("http://other:8123/api/webhook/other-id", WEBHOOK_URL, "whid") is False
    # A deliberate non-webhook endpoint → left alone.
    assert _should_point("https://my.server/ingest", WEBHOOK_URL, "whid") is False


# --- F5: the direct-charging diagnostic is tri-state ---


def _direct_is_on(data: dict) -> bool | None:
    coordinator = _coordinator([])
    coordinator.data = data
    return DirectChargingBinarySensor(coordinator).is_on


def test_direct_charging_binary_sensor_is_tristate() -> None:
    assert _direct_is_on({"directChargingState": True}) is True
    assert _direct_is_on({"directChargingState": False}) is False
    # Unknown (not rooted / mode off) → None, not False.
    assert _direct_is_on({"directChargingState": None}) is None
    assert _direct_is_on({}) is None
