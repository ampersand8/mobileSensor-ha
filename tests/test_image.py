"""Behavioural tests for the per-schedule camera image entity."""

from __future__ import annotations

import base64
from unittest.mock import MagicMock

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT
from homeassistant.core import HomeAssistant

from custom_components.mobilesensor import image
from custom_components.mobilesensor.const import (
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_MODEL,
    CONF_SW_VERSION,
    DOMAIN,
)
from custom_components.mobilesensor.image import MobileSensorImage
from custom_components.mobilesensor.webhook import Reading

# A tiny SOI+EOI JPEG — the same bytes the app's golden fixture encodes ("/9j/2Q==").
_JPEG = bytes([0xFF, 0xD8, 0xFF, 0xD9])
_JPEG_B64 = base64.b64encode(_JPEG).decode()


def _coordinator() -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "e1"
    entry.title = "Pixel 7"
    entry.data = {
        CONF_HOST: "192.168.1.5",
        CONF_PORT: 8080,
        CONF_PASSWORD: "",
        CONF_DEVICE_ID: "abc-123",
        CONF_DEVICE_NAME: "Pixel 7",
        CONF_MODEL: "Pixel 7",
        CONF_SW_VERSION: "0.5.0",
    }
    coordinator = MagicMock()
    coordinator.entry = entry
    return coordinator


def _reading(**kwargs) -> Reading:
    return Reading(
        text="",
        timestamp="2026-06-13T09:05:00Z",
        schedule="Lab Bench",
        schedule_id="bench",
        **kwargs,
    )


async def test_image_decodes_and_serves_jpeg(hass: HomeAssistant) -> None:
    img = MobileSensorImage(hass, _coordinator(), "bench", "Lab Bench")

    img._apply(
        _reading(camera={"jpegBase64": _JPEG_B64, "width": 1280, "height": 960, "quality": 70})
    )

    assert await img.async_image() == _JPEG
    assert img.content_type == "image/jpeg"
    assert img.image_last_updated is not None


async def test_image_none_camera_keeps_last_frame(hass: HomeAssistant) -> None:
    img = MobileSensorImage(hass, _coordinator(), "bench", "Lab Bench")

    img._apply(_reading(camera={"jpegBase64": _JPEG_B64}))
    assert await img.async_image() == _JPEG

    # A reading that carried no camera sensor must not clobber the last frame.
    img._apply(_reading(camera=None))
    assert await img.async_image() == _JPEG


async def test_image_ignores_undecodable_base64(hass: HomeAssistant) -> None:
    img = MobileSensorImage(hass, _coordinator(), "bench", "Lab Bench")

    img._apply(_reading(camera={"jpegBase64": "not valid base64 !!!"}))
    assert await img.async_image() is None


async def test_image_unique_id(hass: HomeAssistant) -> None:
    img = MobileSensorImage(hass, _coordinator(), "bench", "Lab Bench")
    assert img.unique_id == "abc-123_bench_snapshot"


async def test_async_setup_entry_only_builds_camera_schedules(hass: HomeAssistant) -> None:
    coordinator = _coordinator()
    coordinator.schedules = [
        {
            "id": "bench",
            "name": "Lab Bench",
            "sensors": [{"type": "ocr"}, {"type": "camera"}],
        },
        {
            "id": "garage",
            "name": "Garage Meter",
            "sensors": [{"type": "ocr"}],
        },
    ]
    coordinator.async_add_listener = MagicMock(return_value=lambda: None)

    entry = coordinator.entry
    entry.async_on_unload = MagicMock()

    runtime = MagicMock()
    runtime.coordinator = coordinator
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = runtime

    added: list = []
    await image.async_setup_entry(hass, entry, lambda entities: added.extend(entities))

    # Only the "bench" schedule carries a camera sensor → exactly one image entity.
    assert len(added) == 1
    assert isinstance(added[0], MobileSensorImage)
    assert added[0].unique_id == "abc-123_bench_snapshot"
