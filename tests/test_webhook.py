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
