"""The mobileSensor integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from homeassistant.components import webhook as ha_webhook
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.network import NoURLAvailableError

from .api import AuthError, ConnectError, HttpError, MobileSensorApi
from .const import APP_DEFAULT_ENDPOINT, CONF_WEBHOOK_ID, DOMAIN, WEBHOOK_PATH_MARKER
from .coordinator import MobileSensorCoordinator
from .webhook import async_register_webhook, async_unregister_webhook

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.DEVICE_TRACKER,
    Platform.IMAGE,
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

    # Best-effort: point each schedule at our webhook so readings start flowing.
    # All failure here is non-fatal — the user may already have it pointed
    # correctly, or they can set endpoints manually from the app.
    await _async_point_schedules_at_webhook(hass, entry, api, coordinator, webhook_id)

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = RuntimeData(api=api, coordinator=coordinator)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


def _should_point(endpoint: str, webhook_url: str, webhook_id: str) -> bool:
    """Whether a schedule's endpoint should be (re)pointed at our webhook.

    Leaves a deliberate custom endpoint alone; (re)points blank endpoints and the app's factory
    default. A URL that already targets *this* webhook id (same HA, but a stale host/scheme/port)
    gets re-pointed; a URL carrying a *different* webhook id (a different Home Assistant, or this
    HA's deliberately-chosen external URL) is left alone. Skips one already pointed exactly at us.
    """
    if endpoint == webhook_url:
        return False
    if not endpoint or endpoint == APP_DEFAULT_ENDPOINT:
        return True
    if WEBHOOK_PATH_MARKER in endpoint:
        return endpoint.rstrip("/").rsplit("/", 1)[-1] == webhook_id
    return False


def _schedule_write_body(schedule: dict, endpoint: str) -> dict:
    """A ScheduleWriteDto body that keeps the schedule intact but swaps its endpoint."""
    return {
        "id": schedule.get("id"),
        "name": schedule.get("name", ""),
        "endpoint": endpoint,
        "hours": schedule.get("hours", 0),
        "minutes": schedule.get("minutes", 0),
        "seconds": schedule.get("seconds", 10),
        "enabled": schedule.get("enabled", False),
        "sensors": schedule.get("sensors", []),
    }


async def _async_point_schedules_at_webhook(
    hass: HomeAssistant,
    entry: ConfigEntry,
    api: MobileSensorApi,
    coordinator: MobileSensorCoordinator,
    webhook_id: str,
) -> None:
    """Point each schedule at our webhook so its readings reach Home Assistant.

    Prefers the internal (LAN) URL since the phone lives on the local network. Never fails
    setup: a missing HA URL or an unreachable phone is logged and skipped, and any schedule
    the user has deliberately pointed elsewhere is left untouched.
    """
    try:
        # prefer_external=False keeps the LAN URL the phone can actually reach.
        webhook_url = ha_webhook.async_generate_url(hass, webhook_id, prefer_external=False)
    except NoURLAvailableError:
        _LOGGER.warning(
            "No reachable Home Assistant URL is configured, so the phone at %s:%s "
            "can't be pointed at the webhook automatically. Set an internal URL "
            "under Settings → System → Network, or set schedule endpoints in the app.",
            entry.data[CONF_HOST],
            entry.data[CONF_PORT],
        )
        return

    for schedule in coordinator.schedules:
        schedule_id = schedule.get("id")
        endpoint = schedule.get("endpoint") or ""
        if not schedule_id or not _should_point(endpoint, webhook_url, webhook_id):
            continue
        try:
            await api.update_schedule(schedule_id, _schedule_write_body(schedule, webhook_url))
        except (AuthError, ConnectError, HttpError) as err:
            _LOGGER.warning(
                "Could not point schedule %s on %s:%s at the webhook: %s. Readings will "
                "still arrive if the schedule already has a working endpoint.",
                schedule_id,
                entry.data[CONF_HOST],
                entry.data[CONF_PORT],
                err,
            )


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        async_unregister_webhook(hass, entry.data[CONF_WEBHOOK_ID])
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok
