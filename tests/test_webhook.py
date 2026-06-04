"""Tests for the OCR-reading webhook receiver."""

from __future__ import annotations

from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.mobilesensor.const import SIGNAL_READING
from custom_components.mobilesensor.webhook import Reading, async_register_webhook

WEBHOOK_ID = "test-webhook-id"


def _entry() -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "e1"
    entry.title = "Pixel 7"
    return entry


async def _register(hass: HomeAssistant) -> list[Reading]:
    await async_setup_component(hass, "webhook", {})
    entry = _entry()
    async_register_webhook(hass, entry, WEBHOOK_ID)
    received: list[Reading] = []
    async_dispatcher_connect(hass, f"{SIGNAL_READING}_{entry.entry_id}", received.append)
    return received


async def test_valid_reading_dispatches_signal(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(
        f"/api/webhook/{WEBHOOK_ID}",
        json={"text": "42.5 kWh", "timestamp": "2026-05-29T10:00:00Z"},
    )
    assert resp.status == 200
    await hass.async_block_till_done()

    assert len(received) == 1
    assert received[0].text == "42.5 kWh"
    assert received[0].timestamp == "2026-05-29T10:00:00Z"


async def test_non_json_payload_is_rejected(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(f"/api/webhook/{WEBHOOK_ID}", data="not json")
    assert resp.status == 400
    await hass.async_block_till_done()
    assert received == []


async def test_non_string_fields_are_rejected(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(
        f"/api/webhook/{WEBHOOK_ID}",
        json={"text": 5, "timestamp": "2026-05-29T10:00:00Z"},
    )
    assert resp.status == 400
    await hass.async_block_till_done()
    assert received == []


FULL_ENVELOPE = {
    "schedule": "Lab Bench",
    "timestamp": "2026-06-04T10:00:00Z",
    "ocr": {"text": "42.7"},
    "location": {"lat": 37.7, "lon": -122.4, "fixTime": "2026-06-04T10:00:00Z"},
    "wifi": {"networks": [{"ssid": "Home-5G", "bssid": "a4:2b", "rssi": -52, "frequency": 5240}]},
    "bluetooth": {"devices": [{"name": "Mi Band", "address": "C8:00", "rssi": -71}]},
    "light": 412,  # the phone may serialize a whole-number float as an int
    "gyroscope": {"x": 0.1, "y": 0.2, "z": 0.3},
    "magnetometer": {"x": 20.0, "y": -8.0, "z": 43.0},
    "accelerometer": {"x": 0.02, "y": 0.01, "z": 9.79},
}


async def test_full_envelope_dispatches_all_sensor_fields(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(f"/api/webhook/{WEBHOOK_ID}", json=FULL_ENVELOPE)
    assert resp.status == 200
    await hass.async_block_till_done()

    assert len(received) == 1
    reading = received[0]
    assert reading.schedule == "Lab Bench"
    assert reading.timestamp == "2026-06-04T10:00:00Z"
    assert reading.text == "42.7"
    assert reading.location == FULL_ENVELOPE["location"]
    assert reading.wifi == FULL_ENVELOPE["wifi"]["networks"]
    assert reading.bluetooth == FULL_ENVELOPE["bluetooth"]["devices"]
    assert reading.light == 412.0
    assert isinstance(reading.light, float)
    assert reading.gyroscope == FULL_ENVELOPE["gyroscope"]
    assert reading.magnetometer == FULL_ENVELOPE["magnetometer"]
    assert reading.accelerometer == FULL_ENVELOPE["accelerometer"]


async def test_envelope_without_ocr_dispatches_empty_text(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(
        f"/api/webhook/{WEBHOOK_ID}",
        json={"schedule": "S", "timestamp": "2026-06-04T10:00:00Z", "light": 5.0},
    )
    assert resp.status == 200
    await hass.async_block_till_done()

    assert received[0].text == ""
    assert received[0].light == 5.0
    assert received[0].wifi is None  # absent key = sensor unavailable


async def test_envelope_with_empty_scan_lists_keeps_empty_lists(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    """Empty list = scanned, found none — distinct from the key being absent."""
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(
        f"/api/webhook/{WEBHOOK_ID}",
        json={
            "schedule": "S",
            "timestamp": "2026-06-04T10:00:00Z",
            "wifi": {"networks": []},
            "bluetooth": {"devices": []},
        },
    )
    assert resp.status == 200
    await hass.async_block_till_done()

    assert received[0].wifi == []
    assert received[0].bluetooth == []


async def test_envelope_with_mistyped_sensor_fields_degrades_to_none(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(
        f"/api/webhook/{WEBHOOK_ID}",
        json={
            "schedule": "S",
            "timestamp": "2026-06-04T10:00:00Z",
            "light": "bright",
            "wifi": "lots",
            "gyroscope": [1, 2, 3],
        },
    )
    assert resp.status == 200
    await hass.async_block_till_done()

    reading = received[0]
    assert reading.light is None
    assert reading.wifi is None
    assert reading.gyroscope is None


async def test_envelope_without_timestamp_is_rejected(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(f"/api/webhook/{WEBHOOK_ID}", json={"schedule": "S"})
    assert resp.status == 400
    await hass.async_block_till_done()
    assert received == []
