"""HTTP client for the mobileSensor Android app's local REST API.

The app embeds a NanoHTTPD server (default port 8080) protected by optional
HTTP Basic auth. The server is documented in the mobileSensor repo under
`app/src/main/java/com/nuelto/mobilesensor/remote/`. This client wraps each
endpoint and normalises errors so the rest of the integration can treat
auth/connectivity failures distinctly.
"""

from __future__ import annotations

import base64
import logging
from dataclasses import dataclass
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout

_LOGGER = logging.getLogger(__name__)

_REQUEST_TIMEOUT = ClientTimeout(total=10)


class MobileSensorApiError(Exception):
    """Base class for errors talking to the phone."""


class ConnectError(MobileSensorApiError):
    """The phone is unreachable (timeout, connection refused, DNS)."""


class AuthError(MobileSensorApiError):
    """The phone rejected our credentials (HTTP 401)."""


class HttpError(MobileSensorApiError):
    """The phone returned a non-2xx response other than 401."""


@dataclass(frozen=True)
class DeviceInfo:
    """Identifying data returned by GET /api/device."""

    device_id: str
    device_name: str
    model: str
    sw_version: str


class MobileSensorApi:
    """Thin client over the phone's local REST API."""

    def __init__(
        self,
        host: str,
        port: int,
        password: str | None,
        session: ClientSession,
    ) -> None:
        self._host = host
        self._port = port
        self._password = password
        self._session = session

    @property
    def base_url(self) -> str:
        """Return the base URL of the phone's HTTP server."""
        return f"http://{self._host}:{self._port}"

    @property
    def stream_url(self) -> str:
        """Return the MJPEG stream URL."""
        return f"{self.base_url}/stream"

    def auth_header(self) -> dict[str, str]:
        """Return Authorization header dict, or empty if no password is set.

        The app's BasicAuth implementation ignores the username and only
        validates the password; we send a fixed username for clarity.
        """
        if not self._password:
            return {}
        token = base64.b64encode(f"ha:{self._password}".encode()).decode("ascii")
        return {"Authorization": f"Basic {token}"}

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: Any | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        try:
            async with self._session.request(
                method,
                url,
                json=json,
                headers=self.auth_header(),
                timeout=_REQUEST_TIMEOUT,
            ) as resp:
                if resp.status == 401:
                    raise AuthError(f"{method} {path} returned 401")
                if resp.status >= 400:
                    body = await resp.text()
                    raise HttpError(f"{method} {path} returned {resp.status}: {body[:200]}")
                if resp.content_type == "application/json":
                    return await resp.json()
                return await resp.text()
        except (TimeoutError, ClientError) as err:
            raise ConnectError(f"{method} {path} failed: {err}") from err

    # --- Endpoint wrappers ---

    async def get_state(self) -> dict[str, Any]:
        """GET /api/state — device-global runtime (battery, torch, rooted)."""
        return await self._request("GET", "/api/state")

    async def get_schedules(self) -> list[dict[str, Any]]:
        """GET /api/schedules — every schedule, config plus live runtime merged in.

        Each item is a ScheduleDto: id/name/endpoint/hours/minutes/seconds/enabled/
        sensors[] plus isActive/countdown/lastRunIso.
        """
        result = await self._request("GET", "/api/schedules")
        return result if isinstance(result, list) else []

    async def get_schedule(self, schedule_id: str) -> dict[str, Any]:
        """GET /api/schedules/{id} — one schedule."""
        return await self._request("GET", f"/api/schedules/{schedule_id}")

    async def update_schedule(self, schedule_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """POST /api/schedules/{id} — replace a schedule (used to set its endpoint)."""
        return await self._request("POST", f"/api/schedules/{schedule_id}", json=body)

    async def enable_schedule(self, schedule_id: str) -> None:
        """POST /api/schedules/{id}/enable — start exactly this schedule."""
        await self._request("POST", f"/api/schedules/{schedule_id}/enable")

    async def disable_schedule(self, schedule_id: str) -> None:
        """POST /api/schedules/{id}/disable — pause exactly this schedule."""
        await self._request("POST", f"/api/schedules/{schedule_id}/disable")

    async def capture_schedule(self, schedule_id: str) -> None:
        """POST /api/schedules/{id}/capture — one immediate capture for this schedule."""
        await self._request("POST", f"/api/schedules/{schedule_id}/capture")

    async def set_flash(self, on: bool) -> None:
        """POST /api/flash — toggle the camera torch."""
        await self._request("POST", "/api/flash", json={"on": on})

    async def get_device(self) -> DeviceInfo:
        """GET /api/device — stable identity for HA's device registry."""
        data = await self._request("GET", "/api/device")
        return DeviceInfo(
            device_id=data["deviceId"],
            device_name=data.get("deviceName") or data["deviceId"],
            model=data.get("model", ""),
            sw_version=data.get("swVersion", ""),
        )
