"""The mobileSensor integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from homeassistant.components import webhook as ha_webhook
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import AuthError, ConnectError, MobileSensorApi
from .const import CONF_WEBHOOK_ID, DOMAIN
from .coordinator import MobileSensorCoordinator
from .webhook import async_register_webhook, async_unregister_webhook

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.SENSOR,
    Platform.SWITCH,
]


@dataclass
class RuntimeData:
    """Per-entry runtime objects stored on hass.data[DOMAIN][entry_id]."""

    api: MobileSensorApi
    coordinator: MobileSensorCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up mobileSensor from a config entry."""
    session = async_get_clientsession(hass)
    api = MobileSensorApi(
        host=entry.data[CONF_HOST],
        port=entry.data[CONF_PORT],
        password=entry.data.get(CONF_PASSWORD) or None,
        session=session,
    )

    coordinator = MobileSensorCoordinator(hass, api, entry)
    await coordinator.async_config_entry_first_refresh()

    # Listen for OCR readings the phone pushes to HA.
    webhook_id: str = entry.data[CONF_WEBHOOK_ID]
    async_register_webhook(hass, entry, webhook_id)

    # Best-effort: point the phone at our webhook so readings start flowing.
    # Failure here is non-fatal — the user may already have it pointed correctly,
    # or they can do it manually from the app.
    try:
        webhook_url = ha_webhook.async_generate_url(hass, webhook_id)
        await api.patch_config({"endpoint": webhook_url})
    except (AuthError, ConnectError) as err:
        _LOGGER.warning(
            "Could not push webhook URL to %s:%s: %s. Readings will still arrive "
            "if the phone is already configured with a working endpoint.",
            entry.data[CONF_HOST],
            entry.data[CONF_PORT],
            err,
        )

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = RuntimeData(
        api=api, coordinator=coordinator
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        async_unregister_webhook(hass, entry.data[CONF_WEBHOOK_ID])
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok
