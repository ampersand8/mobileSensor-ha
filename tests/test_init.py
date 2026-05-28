"""Tests for setup/unload and the best-effort per-schedule webhook-URL push."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.network import NoURLAvailableError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.mobilesensor.const import (
    APP_DEFAULT_ENDPOINT,
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_MODEL,
    CONF_SW_VERSION,
    CONF_WEBHOOK_ID,
    DOMAIN,
)

WEBHOOK_ID = "whid"
WEBHOOK_URL = f"http://homeassistant.local:8123/api/webhook/{WEBHOOK_ID}"

# The camera platform pulls in homeassistant.components.camera, whose import
# chain requires the optional native `turbojpeg` wheel. That isn't part of the
# HA test deps, so we forward only the lightweight platforms here (image included)
# and cover the camera separately (guarded by importorskip).
_PLATFORMS_NO_CAMERA = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.DEVICE_TRACKER,
    Platform.IMAGE,
    Platform.SENSOR,
    Platform.SWITCH,
]


def _entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id="abc-123",
        title="Pixel 7",
        data={
            CONF_HOST: "192.168.1.5",
            CONF_PORT: 8080,
            CONF_PASSWORD: "",
            CONF_DEVICE_ID: "abc-123",
            CONF_DEVICE_NAME: "Pixel 7",
            CONF_MODEL: "Pixel 7",
            CONF_SW_VERSION: "0.2.0",
            CONF_WEBHOOK_ID: WEBHOOK_ID,
        },
    )


def _schedule(
    schedule_id: str = "garage",
    *,
    endpoint: str = APP_DEFAULT_ENDPOINT,
    name: str = "Garage Meter",
) -> dict:
    """A ScheduleDto-shaped dict with an OCR sensor so per-schedule entities appear."""
    return {
        "id": schedule_id,
        "name": name,
        "endpoint": endpoint,
        "hours": 0,
        "minutes": 5,
        "seconds": 0,
        "enabled": True,
        "sensors": [{"id": f"{schedule_id}-ocr", "type": "ocr"}],
        "isActive": True,
        "countdown": "00:04:30",
        "lastRunIso": "2026-06-13T09:00:00Z",
    }


def _api(schedules: list[dict] | None = None) -> MagicMock:
    api = MagicMock()
    api.get_state = AsyncMock(
        return_value={
            "battery": {"level": 50, "isCharging": False, "isFull": False},
            "isRooted": False,
            "torchOn": False,
            "directChargingState": None,
        }
    )
    api.get_schedules = AsyncMock(
        return_value=schedules if schedules is not None else [_schedule()]
    )
    api.update_schedule = AsyncMock(return_value={})
    api.stream_url = "http://192.168.1.5:8080/stream"
    return api


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, api: MagicMock, **gen):
    """Set up the entry with a mocked API and a patched webhook URL generator."""
    entry.add_to_hass(hass)
    with (
        patch("custom_components.mobilesensor.MobileSensorApi", return_value=api),
        patch("custom_components.mobilesensor.ha_webhook.async_generate_url", **gen),
        patch("custom_components.mobilesensor.PLATFORMS", _PLATFORMS_NO_CAMERA),
    ):
        ok = await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return ok


async def test_setup_creates_entities_and_pushes_webhook(hass: HomeAssistant) -> None:
    entry = _entry()
    # Endpoint is the app's factory default → it gets (re)pointed at our webhook.
    api = _api([_schedule("garage", endpoint=APP_DEFAULT_ENDPOINT)])

    assert await _setup(hass, entry, api, return_value=WEBHOOK_URL)

    assert entry.state is ConfigEntryState.LOADED
    # The schedule's endpoint differed from our webhook → it gets pushed via
    # update_schedule with a body carrying the webhook URL as the endpoint.
    api.update_schedule.assert_awaited_once()
    sched_id, body = api.update_schedule.await_args.args
    assert sched_id == "garage"
    assert body["endpoint"] == WEBHOOK_URL
    # The webhook is registered to receive readings.
    assert WEBHOOK_ID in hass.data.get("webhook", {})
    # Platforms forwarded and produced per-schedule entities.
    registry = er.async_get(hass)
    entities = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert entities


async def test_setup_pushes_when_endpoint_blank(hass: HomeAssistant) -> None:
    entry = _entry()
    api = _api([_schedule("garage", endpoint="")])

    assert await _setup(hass, entry, api, return_value=WEBHOOK_URL)

    assert entry.state is ConfigEntryState.LOADED
    api.update_schedule.assert_awaited_once()
    sched_id, body = api.update_schedule.await_args.args
    assert sched_id == "garage"
    assert body["endpoint"] == WEBHOOK_URL


async def test_setup_skips_push_when_endpoint_already_matches(
    hass: HomeAssistant,
) -> None:
    entry = _entry()
    api = _api([_schedule("garage", endpoint=WEBHOOK_URL)])

    assert await _setup(hass, entry, api, return_value=WEBHOOK_URL)

    assert entry.state is ConfigEntryState.LOADED
    api.update_schedule.assert_not_awaited()


async def test_setup_survives_missing_ha_url(hass: HomeAssistant) -> None:
    entry = _entry()
    api = _api([_schedule("garage", endpoint=APP_DEFAULT_ENDPOINT)])

    assert await _setup(hass, entry, api, side_effect=NoURLAvailableError)

    assert entry.state is ConfigEntryState.LOADED
    # No reachable URL → nothing pushed, but setup still succeeds.
    api.update_schedule.assert_not_awaited()


async def test_unload_unregisters_webhook(hass: HomeAssistant) -> None:
    entry = _entry()
    api = _api()

    assert await _setup(hass, entry, api, return_value=WEBHOOK_URL)
    assert WEBHOOK_ID in hass.data.get("webhook", {})

    with patch("custom_components.mobilesensor.PLATFORMS", _PLATFORMS_NO_CAMERA):
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.NOT_LOADED
    assert WEBHOOK_ID not in hass.data.get("webhook", {})


async def test_camera_uses_basic_auth_when_password_set(hass: HomeAssistant) -> None:
    """The MJPEG camera streams from /stream with Basic auth when a password is set."""
    # The camera platform needs homeassistant.components.camera, which imports
    # the optional native `turbojpeg` wheel — skip cleanly if it's unavailable.
    pytest.importorskip("homeassistant.components.camera")
    from homeassistant.const import HTTP_BASIC_AUTHENTICATION

    from custom_components.mobilesensor import RuntimeData, camera

    entry = _entry()
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="abc-123",
        title="Pixel 7",
        data={**entry.data, CONF_PASSWORD: "s3cr3t"},
    )
    entry.add_to_hass(hass)

    api = _api()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = RuntimeData(
        api=api, coordinator=MagicMock(entry=entry)
    )

    added: list = []
    await camera.async_setup_entry(hass, entry, lambda entities: added.extend(entities))

    assert len(added) == 1
    cam = added[0]
    assert cam._mjpeg_url == "http://192.168.1.5:8080/stream"
    assert cam._authentication == HTTP_BASIC_AUTHENTICATION
    assert cam._username == "ha"
