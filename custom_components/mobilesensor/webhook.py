"""Webhook receiver for capture readings pushed by the phone."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from aiohttp.web import Request, Response
from homeassistant.components import webhook as ha_webhook
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import DOMAIN, SIGNAL_READING

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Reading:
    """A single capture pushed by the phone.

    Every schedule POSTs the same *envelope*: ``{schedule, scheduleId, timestamp}`` plus one
    optional key per sensor (the key set is locked by the app's ``EnvelopeContractTest``).
    ``schedule_id`` is the stable id used to attribute the reading to the right schedule's
    entities — robust across renames and duplicate schedule names; ``schedule`` is the
    human-readable name.

    ``text`` is the raw OCR output ("" when the capture carried no OCR sensor) and
    ``timestamp`` is an ISO-8601 UTC string produced by the phone's clock. A ``None`` sensor
    field means the capture didn't carry that sensor (or it was unavailable on the phone);
    an empty wifi/bluetooth list means the scan ran and found nothing.
    """

    text: str
    timestamp: str
    schedule: str | None = None
    schedule_id: str | None = None
    location: dict | None = None  # {lat, lon, alt?, accuracy?, speed?, bearing?, fixTime}
    wifi: list[dict] | None = None  # [{ssid, bssid, rssi(dBm), frequency(MHz)}]
    bluetooth: list[dict] | None = None  # [{name?, address, rssi(dBm)}]
    light: float | None = None  # lux
    gyroscope: dict | None = None  # {x, y, z} rad/s
    magnetometer: dict | None = None  # {x, y, z} µT
    accelerometer: dict | None = None  # {x, y, z} m/s²
    camera: dict | None = None  # {jpegBase64, width, height, quality}


def _opt_dict(payload: dict, key: str) -> dict | None:
    """A dict-valued envelope field, or None when absent/mistyped."""
    value = payload.get(key)
    return value if isinstance(value, dict) else None


def _opt_scan_list(payload: dict, key: str, items_key: str) -> list[dict] | None:
    """Unwrap a scan field (``{"<items_key>": [...]}``) into its item list."""
    wrapper = payload.get(key)
    if not isinstance(wrapper, dict):
        return None
    items = wrapper.get(items_key)
    if not isinstance(items, list):
        return None
    return [item for item in items if isinstance(item, dict)]


def _opt_number(payload: dict, key: str) -> float | None:
    """A numeric envelope field coerced to float (the phone may send light as an int)."""
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _parse_envelope(payload: dict) -> Reading | None:
    """Parse a multi-sensor envelope; None when the required fields are unusable.

    Individual sensor fields are best-effort: a mistyped field degrades to None (sensor
    absent) rather than rejecting the whole reading.
    """
    schedule = payload.get("schedule")
    timestamp = payload.get("timestamp")
    if not isinstance(schedule, str) or not isinstance(timestamp, str):
        return None
    schedule_id = payload.get("scheduleId")
    if not isinstance(schedule_id, str):
        schedule_id = None
    ocr = payload.get("ocr")
    text = ocr.get("text") if isinstance(ocr, dict) else ""
    if not isinstance(text, str):
        text = ""
    return Reading(
        text=text,
        timestamp=timestamp,
        schedule=schedule,
        schedule_id=schedule_id,
        location=_opt_dict(payload, "location"),
        wifi=_opt_scan_list(payload, "wifi", "networks"),
        bluetooth=_opt_scan_list(payload, "bluetooth", "devices"),
        light=_opt_number(payload, "light"),
        gyroscope=_opt_dict(payload, "gyroscope"),
        magnetometer=_opt_dict(payload, "magnetometer"),
        accelerometer=_opt_dict(payload, "accelerometer"),
        camera=_opt_dict(payload, "camera"),
    )


@callback
def async_register_webhook(hass: HomeAssistant, entry: ConfigEntry, webhook_id: str) -> None:
    """Register the webhook that receives capture readings from the phone."""

    async def _handle(hass: HomeAssistant, _webhook_id: str, request: Request) -> Response:
        try:
            payload = await request.json()
        except (json.JSONDecodeError, ValueError):
            _LOGGER.warning("Webhook %s received non-JSON payload", _webhook_id)
            return Response(status=400, text="invalid json")
        if not isinstance(payload, dict):
            _LOGGER.warning("Webhook %s received non-object payload", _webhook_id)
            return Response(status=400, text="invalid json")

        # Every schedule POSTs the same canonical envelope (see app PayloadBuilder).
        reading = _parse_envelope(payload)
        if reading is None:
            _LOGGER.warning(
                "Webhook %s envelope missing schedule/timestamp strings: %r",
                _webhook_id,
                payload,
            )
            return Response(status=400, text="invalid envelope")

        async_dispatcher_send(hass, f"{SIGNAL_READING}_{entry.entry_id}", reading)
        return Response(status=200, text="ok")

    ha_webhook.async_register(
        hass,
        DOMAIN,
        f"mobileSensor {entry.title}",
        webhook_id,
        _handle,
        local_only=True,
    )


@callback
def async_unregister_webhook(hass: HomeAssistant, webhook_id: str) -> None:
    """Tear down a previously registered webhook."""
    ha_webhook.async_unregister(hass, webhook_id)
