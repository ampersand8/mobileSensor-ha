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


async def test_get_schedules_returns_list() -> None:
    async with ClientSession() as session:
        api = MobileSensorApi("phone", 8080, None, session)
        with aioresponses() as m:
            m.get("http://phone:8080/api/schedules", payload=[{"id": "s1"}, {"id": "s2"}])
            assert await api.get_schedules() == [{"id": "s1"}, {"id": "s2"}]


async def test_get_schedules_coerces_non_list_to_empty() -> None:
    async with ClientSession() as session:
        api = MobileSensorApi("phone", 8080, None, session)
        with aioresponses() as m:
            m.get("http://phone:8080/api/schedules", payload={"unexpected": True})
            assert await api.get_schedules() == []


async def test_schedule_lifecycle_actions_hit_their_paths() -> None:
    async with ClientSession() as session:
        api = MobileSensorApi("phone", 8080, None, session)
        with aioresponses() as m:
            m.post("http://phone:8080/api/schedules/s1/enable", payload={"ok": True})
            m.post("http://phone:8080/api/schedules/s1/disable", payload={"ok": True})
            m.post("http://phone:8080/api/schedules/s1/capture", payload={"ok": True})
            await api.enable_schedule("s1")
            await api.disable_schedule("s1")
            await api.capture_schedule("s1")
            assert len(m.requests) == 3


async def test_update_schedule_sends_body() -> None:
    async with ClientSession() as session:
        api = MobileSensorApi("phone", 8080, None, session)
        with aioresponses() as m:
            m.post("http://phone:8080/api/schedules/s1", payload={"id": "s1", "endpoint": "x"})
            result = await api.update_schedule("s1", {"endpoint": "x"})
            assert result == {"id": "s1", "endpoint": "x"}

            request_key = next(iter(m.requests))
            assert m.requests[request_key][0].kwargs["json"] == {"endpoint": "x"}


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
