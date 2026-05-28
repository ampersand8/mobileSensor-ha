"""Image: per-schedule still photo pushed by the phone's camera sensor.

The camera sensor rides the same capture envelope as every other sensor — each capture carries a
``camera`` object with a base64-encoded JPEG (see the app's ``PayloadBuilder``). This entity decodes
those bytes and serves them through Home Assistant's image proxy, refreshing whenever a new capture
arrives. Created only for schedules that actually carry a camera sensor.
"""

from __future__ import annotations

import base64
import binascii
import logging
from typing import Any

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .entity import SchedulePushEntity, setup_schedule_entities
from .sensor import schedule_sensor_types
from .webhook import Reading

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = hass.data[DOMAIN][entry.entry_id]
    coordinator = runtime.coordinator

    def build(schedule: dict[str, Any]) -> list[Entity]:
        if "camera" not in schedule_sensor_types(schedule):
            return []
        sid = schedule["id"]
        name = schedule.get("name") or sid
        return [MobileSensorImage(hass, coordinator, sid, name)]

    setup_schedule_entities(entry, coordinator, async_add_entities, build)


class MobileSensorImage(SchedulePushEntity, ImageEntity):
    """A still image fed by a schedule's camera captures (base64 JPEG in the webhook envelope)."""

    _attr_content_type = "image/jpeg"

    def __init__(
        self, hass: HomeAssistant, coordinator, schedule_id: str, schedule_name: str
    ) -> None:
        SchedulePushEntity.__init__(self, coordinator, schedule_id, schedule_name, key="snapshot")
        ImageEntity.__init__(self, hass)
        self._image_bytes: bytes | None = None

    def _apply(self, reading: Reading) -> None:
        cam = reading.camera
        if not isinstance(cam, dict):
            return
        encoded = cam.get("jpegBase64")
        if not isinstance(encoded, str):
            return
        try:
            self._image_bytes = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            _LOGGER.debug("Schedule %s sent an undecodable camera image", self._schedule_id)
            return
        # Bump the timestamp so HA's image proxy refetches the new frame.
        self._attr_image_last_updated = (
            dt_util.parse_datetime(reading.timestamp) or dt_util.utcnow()
        )

    async def async_image(self) -> bytes | None:
        return self._image_bytes
