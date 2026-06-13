"""DataUpdateCoordinator polling the phone's /api/state endpoint."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import AuthError, ConnectError, HttpError, MobileSensorApi
from .const import DEFAULT_SCAN_INTERVAL_SECONDS, DOMAIN

_LOGGER = logging.getLogger(__name__)


class MobileSensorCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls the phone on a slow tick.

    Combines two endpoints into one snapshot: device-global runtime from ``/api/state``
    (battery, torch, rooted) and the per-schedule config+runtime list from
    ``/api/schedules``. The merged ``data`` looks like::

        {
            "battery": {...}, "isRooted": bool, "torchOn": bool,
            "directChargingState": bool | None,
            "schedules": [ <ScheduleDto>, ... ],   # each with isActive/countdown/sensors
        }
    """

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
            state = await self.api.get_state()
            schedules = await self.api.get_schedules()
        except AuthError as err:
            # Triggers reauth flow in HA.
            raise ConfigEntryAuthFailed(str(err)) from err
        except (ConnectError, HttpError) as err:
            raise UpdateFailed(str(err)) from err
        return {
            "battery": state.get("battery") or {},
            "isRooted": state.get("isRooted"),
            "torchOn": state.get("torchOn"),
            "directChargingState": state.get("directChargingState"),
            "schedules": schedules,
        }

    @property
    def schedules(self) -> list[dict[str, Any]]:
        """The list of schedule dicts from the latest poll (empty before first refresh)."""
        return (self.data or {}).get("schedules") or []

    def schedule(self, schedule_id: str) -> dict[str, Any] | None:
        """Look up one schedule by its stable id, or None if it no longer exists."""
        return next((s for s in self.schedules if s.get("id") == schedule_id), None)
