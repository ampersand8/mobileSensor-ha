"""Tests for the mobileSensor HTTP client."""

from __future__ import annotations

import base64

import pytest
from aiohttp import ClientConnectionError, ClientSession
from aioresponses import aioresponses

from custom_components.mobilesensor.api import (
    AuthError,
    ConnectError,
    DeviceInfo,
    HttpError,
    MobileSensorApi,
)


async def test_auth_header_blank_when_no_password() -> None:
    async with ClientSession() as session:
        api = MobileSensorApi("phone", 8080, None, session)
        assert api.auth_header() == {}


async def test_auth_header_basic_when_password_set() -> None:
    async with ClientSession() as session:
        api = MobileSensorApi("phone", 8080, "s3cr3t", session)
        expected = base64.b64encode(b"ha:s3cr3t").decode("ascii")
        assert api.auth_header() == {"Authorization": f"Basic {expected}"}


async def test_get_state_returns_json() -> None:
    async with ClientSession() as session:
        api = MobileSensorApi("phone", 8080, None, session)
        with aioresponses() as m:
            m.get("http://phone:8080/api/state", payload={"isActive": True})
            assert await api.get_state() == {"isActive": True}


async def test_401_raises_auth_error() -> None:
    async with ClientSession() as session:
        api = MobileSensorApi("phone", 8080, "wrong", session)
        with aioresponses() as m:
            m.get("http://phone:8080/api/state", status=401)
            with pytest.raises(AuthError):
                await api.get_state()


async def test_500_raises_http_error() -> None:
    async with ClientSession() as session:
        api = MobileSensorApi("phone", 8080, None, session)
        with aioresponses() as m:
            m.get("http://phone:8080/api/state", status=500, body="oops")
            with pytest.raises(HttpError):
                await api.get_state()


async def test_connection_failure_raises_connect_error() -> None:
    async with ClientSession() as session:
        api = MobileSensorApi("phone", 8080, None, session)
        with aioresponses() as m:
            m.get(
                "http://phone:8080/api/state",
                exception=ClientConnectionError("boom"),
            )
            with pytest.raises(ConnectError):
                await api.get_state()


async def test_patch_config_sends_json_body() -> None:
    async with ClientSession() as session:
        api = MobileSensorApi("phone", 8080, None, session)
        with aioresponses() as m:
            m.post("http://phone:8080/api/config", payload={"endpoint": "x"})
            result = await api.patch_config({"endpoint": "x"})
            assert result == {"endpoint": "x"}

            # The recorded request should carry the body.
            request_key = next(iter(m.requests))
            request_body = m.requests[request_key][0].kwargs["json"]
            assert request_body == {"endpoint": "x"}


async def test_set_flash_serialises_payload() -> None:
    async with ClientSession() as session:
        api = MobileSensorApi("phone", 8080, None, session)
        with aioresponses() as m:
            m.post("http://phone:8080/api/flash", payload={"ok": True})
            await api.set_flash(True)

            request_key = next(iter(m.requests))
            assert m.requests[request_key][0].kwargs["json"] == {"on": True}


async def test_get_device_maps_to_dataclass() -> None:
    async with ClientSession() as session:
        api = MobileSensorApi("phone", 8080, None, session)
        with aioresponses() as m:
            m.get(
                "http://phone:8080/api/device",
                payload={
                    "deviceId": "abc-123",
                    "deviceName": "Pixel 7",
                    "model": "Pixel 7",
                    "swVersion": "0.2.0",
                },
            )
            assert await api.get_device() == DeviceInfo(
                device_id="abc-123",
                device_name="Pixel 7",
                model="Pixel 7",
                sw_version="0.2.0",
            )


async def test_get_device_falls_back_to_id_when_name_missing() -> None:
    async with ClientSession() as session:
        api = MobileSensorApi("phone", 8080, None, session)
        with aioresponses() as m:
            m.get(
                "http://phone:8080/api/device",
                payload={"deviceId": "abc-123"},
            )
            result = await api.get_device()
            assert result.device_name == "abc-123"
