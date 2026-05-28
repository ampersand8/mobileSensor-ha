"""Webhook receiver for OCR readings pushed by the phone."""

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
    """A single OCR reading pushed by the phone.

    `text` is the raw OCR output (possibly empty if no text was recognised).
    `timestamp` is an ISO-8601 UTC string produced by the phone's clock.
    """

    text: str
    timestamp: str


@callback
def async_register_webhook(
    hass: HomeAssistant, entry: ConfigEntry, webhook_id: str
) -> None:
    """Register the webhook that receives OCR readings from the phone."""

    async def _handle(hass: HomeAssistant, _webhook_id: str, request: Request) -> Response:
        try:
            payload = await request.json()
        except (json.JSONDecodeError, ValueError):
            _LOGGER.warning("Webhook %s received non-JSON payload", _webhook_id)
            return Response(status=400, text="invalid json")

        text = payload.get("text", "")
        timestamp = payload.get("timestamp", "")
        if not isinstance(text, str) or not isinstance(timestamp, str):
            _LOGGER.warning(
                "Webhook %s payload missing expected string fields: %r",
                _webhook_id,
                payload,
            )
            return Response(status=400, text="missing text/timestamp")

        reading = Reading(text=text, timestamp=timestamp)
        async_dispatcher_send(
            hass, f"{SIGNAL_READING}_{entry.entry_id}", reading
        )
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
