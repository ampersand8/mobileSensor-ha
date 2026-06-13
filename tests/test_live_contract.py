"""Live end-to-end contract test: the real client/coordinator vs a real HTTP server.

A small aiohttp server stands in for the phone, answering the ``/api/*`` routes from the golden
fixtures (the app's real serialized output). The integration's real ``MobileSensorApi`` client and
``MobileSensorCoordinator`` then talk to it over an actual socket — exercising URL building, the
``ha:{password}`` Basic-auth header, JSON decoding, and the two-endpoint coordinator merge against
the wire protocol, not a mock. This is the "drive mobileSensor-ha against the app's contract"
integration that complements the byte-level lock in ``test_contract.py``.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from unittest.mock import MagicMock

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer
from homeassistant.core import HomeAssistant

from custom_components.mobilesensor.api import DeviceInfo, MobileSensorApi
from custom_components.mobilesensor.coordinator import MobileSensorCoordinator

CONTRACT_DIR = Path(__file__).parent / "contract"


def _load(name: str) -> dict | list:
    return json.loads((CONTRACT_DIR / name).read_text())


def _build_app() -> web.Application:
    """An aiohttp app that serves the contract fixtures and records writes."""
    app = web.Application()
    captured: dict[str, list] = {
        "auth": [],
        "flash": [],
        "enable": [],
        "disable": [],
        "capture": [],
        "update": [],
    }

    async def device(request: web.Request) -> web.Response:
        captured["auth"].append(request.headers.get("Authorization"))
        return web.json_response(_load("device.json"))

    async def state(_: web.Request) -> web.Response:
        return web.json_response(_load("state.json"))

    async def schedules(_: web.Request) -> web.Response:
        return web.json_response(_load("schedules.json"))

    async def flash(request: web.Request) -> web.Response:
        captured["flash"].append(await request.json())
        return web.json_response({"ok": True})

    def _action(key: str):
        async def handler(request: web.Request) -> web.Response:
            captured[key].append(request.match_info["sid"])
            return web.json_response({"ok": True})

        return handler

    async def update(request: web.Request) -> web.Response:
        captured["update"].append((request.match_info["sid"], await request.json()))
        return web.json_response(await request.json())

    app.router.add_get("/api/device", device)
    app.router.add_get("/api/state", state)
    app.router.add_get("/api/schedules", schedules)
    app.router.add_post("/api/flash", flash)
    app.router.add_post("/api/schedules/{sid}/enable", _action("enable"))
    app.router.add_post("/api/schedules/{sid}/disable", _action("disable"))
    app.router.add_post("/api/schedules/{sid}/capture", _action("capture"))
    app.router.add_post("/api/schedules/{sid}", update)
    app["captured"] = captured
    return app


async def test_client_speaks_the_contract_over_a_live_server(socket_enabled: None) -> None:
    server = TestServer(_build_app())
    await server.start_server()
    try:
        async with aiohttp.ClientSession() as session:
            api = MobileSensorApi(server.host, server.port, "s3cr3t", session)

            assert await api.get_device() == DeviceInfo(
                device_id="phone-abc",
                device_name="Pixel 7",
                model="Pixel 7",
                sw_version="2.0",
            )

            state = await api.get_state()
            assert state["battery"]["level"] == 85
            assert state["torchOn"] is True

            scheds = await api.get_schedules()
            assert {s["id"] for s in scheds} == {"garage", "bench"}

            await api.set_flash(True)
            await api.enable_schedule("bench")
            await api.disable_schedule("garage")
            await api.capture_schedule("bench")
            await api.update_schedule("bench", {"endpoint": "http://ha/api/webhook/x"})

        captured = server.app["captured"]
        # The ha:{password} Basic-auth header reaches the server unchanged.
        expected = "Basic " + base64.b64encode(b"ha:s3cr3t").decode("ascii")
        assert captured["auth"][0] == expected
        assert captured["flash"] == [{"on": True}]
        assert captured["enable"] == ["bench"]
        assert captured["disable"] == ["garage"]
        assert captured["capture"] == ["bench"]
        assert captured["update"][0][0] == "bench"
        assert captured["update"][0][1]["endpoint"] == "http://ha/api/webhook/x"
    finally:
        await server.close()


async def test_coordinator_merges_live_endpoints(
    hass: HomeAssistant, socket_enabled: None
) -> None:
    server = TestServer(_build_app())
    await server.start_server()
    try:
        async with aiohttp.ClientSession() as session:
            api = MobileSensorApi(server.host, server.port, None, session)
            entry = MagicMock()
            entry.entry_id = "e1"
            coordinator = MobileSensorCoordinator(hass, api, entry)

            data = await coordinator._async_update_data()

        assert data["battery"]["level"] == 85
        assert data["isRooted"] is False
        assert data["torchOn"] is True
        assert {s["id"] for s in data["schedules"]} == {"garage", "bench"}
        # The bench schedule's runtime + sensor list survived the round trip.
        bench = next(s for s in data["schedules"] if s["id"] == "bench")
        assert bench["countdown"] == "00:00:20"
        assert {s["type"] for s in bench["sensors"]} == {
            "ocr",
            "location",
            "wifi",
            "bluetooth",
            "light",
            "gyroscope",
            "magnetometer",
            "accelerometer",
            "camera",
        }
    finally:
        await server.close()
