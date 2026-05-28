"""MJPEG camera entity proxying the phone's /stream endpoint."""

from __future__ import annotations

from homeassistant.components.mjpeg import MjpegCamera
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, HTTP_BASIC_AUTHENTICATION
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import build_device_info


class MobileSensorMjpegCamera(MjpegCamera):
    """MjpegCamera that picks up the integration's translation strings."""

    _attr_has_entity_name = True
    _attr_translation_key = "stream"
    _attr_name = None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = hass.data[DOMAIN][entry.entry_id]
    api = runtime.api
    password = entry.data.get(CONF_PASSWORD) or ""

    camera = MobileSensorMjpegCamera(
        name=None,
        mjpeg_url=api.stream_url,
        still_image_url=None,
        authentication=HTTP_BASIC_AUTHENTICATION if password else None,
        username="ha" if password else None,
        password=password,
        verify_ssl=False,
        unique_id=f"{entry.data['device_id']}_camera",
        device_info=build_device_info(entry, entry.data["host"], entry.data["port"]),
    )
    async_add_entities([camera])
