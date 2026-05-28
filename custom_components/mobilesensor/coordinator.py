"""DataUpdateCoordinator polling the phone's /api/state endpoint."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import AuthError, ConnectError, MobileSensorApi, HttpError
from .const import DEFAULT_SCAN_INTERVAL_SECONDS, DOMAIN

_LOGGER = logging.getLogger(__name__)


class MobileSensorCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Pulls /api/state on a slow tick for battery, charging, countdown, etc."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: MobileSensorApi,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL_SECONDS),
        )
        self.api = api
        self.entry = entry

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self.api.get_state()
        except AuthError as err:
            # Triggers reauth flow in HA.
            raise ConfigEntryAuthFailed(str(err)) from err
        except (ConnectError, HttpError) as err:
            raise UpdateFailed(str(err)) from err
