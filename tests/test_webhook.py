"""Tests for the capture-reading webhook receiver.

There is no legacy flat ``{text, timestamp}`` path anymore: every schedule POSTs the
same canonical envelope (``{schedule, scheduleId, timestamp}`` plus one optional key per
sensor). A body without a string ``schedule`` is rejected with HTTP 400 and dispatches
nothing.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.mobilesensor.const import SIGNAL_READING
from custom_components.mobilesensor.webhook import Reading, async_register_webhook

WEBHOOK_ID = "test-webhook-id"

_FIXTURES = Path(__file__).parent / "contract"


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


async def test_flat_body_is_rejected(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    """The old flat {text, timestamp} shape has no string schedule -> 400, no dispatch."""
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(
        f"/api/webhook/{WEBHOOK_ID}",
        json={"text": "42.5 kWh", "timestamp": "2026-05-29T10:00:00Z"},
    )
    assert resp.status == 400
    await hass.async_block_till_done()
    assert received == []


async def test_non_json_payload_is_rejected(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(f"/api/webhook/{WEBHOOK_ID}", data="not json")
    assert resp.status == 400
    await hass.async_block_till_done()
    assert received == []


async def test_non_object_json_is_rejected(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    """A valid-but-non-object JSON body (e.g. a list) -> 400, no dispatch."""
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(f"/api/webhook/{WEBHOOK_ID}", json=[1, 2, 3])
    assert resp.status == 400
    await hass.async_block_till_done()
    assert received == []


async def test_full_envelope_dispatches_all_sensor_fields(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    """The golden full envelope round-trips into a Reading with every sensor populated."""
    envelope = json.loads((_FIXTURES / "envelope_full.json").read_text())
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(f"/api/webhook/{WEBHOOK_ID}", json=envelope)
    assert resp.status == 200
    await hass.async_block_till_done()

    assert len(received) == 1
    reading = received[0]
    assert reading.schedule == envelope["schedule"]
    assert reading.schedule_id == envelope["scheduleId"]
    assert reading.timestamp == envelope["timestamp"]
    assert reading.text == envelope["ocr"]["text"]
    assert reading.location == envelope["location"]
    assert reading.wifi == envelope["wifi"]["networks"]
    assert reading.bluetooth == envelope["bluetooth"]["devices"]
    assert reading.light == 412.0
    assert isinstance(reading.light, float)
    assert reading.gyroscope == envelope["gyroscope"]
    assert reading.magnetometer == envelope["magnetometer"]
    assert reading.accelerometer == envelope["accelerometer"]
    assert reading.camera == envelope["camera"]


async def test_int_light_is_coerced_to_float(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    """The phone may serialize a whole-number lux reading as an int; coerce to float."""
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(
        f"/api/webhook/{WEBHOOK_ID}",
        json={"schedule": "Bench", "timestamp": "2026-06-04T10:00:00Z", "light": 412},
    )
    assert resp.status == 200
    await hass.async_block_till_done()

    assert received[0].light == 412.0
    assert isinstance(received[0].light, float)


async def test_envelope_without_schedule_id_dispatches_with_none_id(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    """No scheduleId -> reading.schedule_id is None but the reading is still accepted."""
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(
        f"/api/webhook/{WEBHOOK_ID}",
        json={
            "schedule": "Lab Bench",
            "timestamp": "2026-06-04T10:00:00Z",
            "ocr": {"text": "42.7"},
        },
    )
    assert resp.status == 200
    await hass.async_block_till_done()

    assert len(received) == 1
    assert received[0].schedule == "Lab Bench"
    assert received[0].schedule_id is None
    assert received[0].text == "42.7"


async def test_non_string_schedule_id_falls_back_to_none(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    """A mistyped scheduleId degrades to None without rejecting the envelope."""
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(
        f"/api/webhook/{WEBHOOK_ID}",
        json={
            "schedule": "Lab Bench",
            "scheduleId": 123,
            "timestamp": "2026-06-04T10:00:00Z",
        },
    )
    assert resp.status == 200
    await hass.async_block_till_done()

    assert received[0].schedule_id is None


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
    """Empty list = scanned, found none -- distinct from the key being absent."""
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
            "camera": "snap",
        },
    )
    assert resp.status == 200
    await hass.async_block_till_done()

    reading = received[0]
    assert reading.light is None
    assert reading.wifi is None
    assert reading.gyroscope is None
    assert reading.camera is None


async def test_envelope_without_timestamp_is_rejected(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(f"/api/webhook/{WEBHOOK_ID}", json={"schedule": "S"})
    assert resp.status == 400
    await hass.async_block_till_done()
    assert received == []


async def test_envelope_without_schedule_is_rejected(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    """No string schedule -> 400 (this is what the old flat body now hits)."""
    received = await _register(hass)
    client = await hass_client_no_auth()

    resp = await client.post(
        f"/api/webhook/{WEBHOOK_ID}",
        json={"timestamp": "2026-06-04T10:00:00Z", "ocr": {"text": "42.7"}},
    )
    assert resp.status == 400
    await hass.async_block_till_done()
    assert received == []
