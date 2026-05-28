"""Config flow for mobileSensor."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.components import webhook as ha_webhook
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import AuthError, ConnectError, MobileSensorApi, HttpError
from .const import (
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_MODEL,
    CONF_SW_VERSION,
    CONF_WEBHOOK_ID,
    DEFAULT_PORT,
    DOMAIN,
    TXT_DEVICE_ID,
    TXT_DEVICE_NAME,
)

_LOGGER = logging.getLogger(__name__)


class MobileSensorConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the user-facing pairing flow."""

    VERSION = 1

    def __init__(self) -> None:
        # Carried between steps: candidate connection info before we've probed.
        self._host: str | None = None
        self._port: int = DEFAULT_PORT
        self._discovered_device_id: str | None = None
        self._discovered_device_name: str | None = None

    # --- Manual entry ---

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Prompt the user for the phone's host and port."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._host = user_input[CONF_HOST].strip()
            self._port = user_input[CONF_PORT]
            return await self.async_step_auth()

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Required(CONF_PORT, default=DEFAULT_PORT): int,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    # --- Zeroconf entry ---

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Handle discovery via mDNS."""
        self._host = discovery_info.host
        self._port = discovery_info.port or DEFAULT_PORT

        properties = discovery_info.properties or {}
        # TXT records sometimes arrive as bytes; normalise to str.
        txt: dict[str, str] = {
            (k.decode() if isinstance(k, bytes) else k): (
                v.decode() if isinstance(v, bytes) else v
            )
            for k, v in properties.items()
            if v is not None
        }
        self._discovered_device_id = txt.get(TXT_DEVICE_ID)
        self._discovered_device_name = txt.get(TXT_DEVICE_NAME)

        if self._discovered_device_id:
            await self.async_set_unique_id(self._discovered_device_id)
            self._abort_if_unique_id_configured(
                updates={CONF_HOST: self._host, CONF_PORT: self._port}
            )

        # Show a friendly title in the discovery card.
        self.context["title_placeholders"] = {
            "name": self._discovered_device_name or self._host or "mobileSensor"
        }
        return await self.async_step_auth()

    # --- Shared auth step (manual + zeroconf converge here) ---

    async def async_step_auth(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for an optional password and probe the phone."""
        assert self._host is not None  # set by user/zeroconf step

        errors: dict[str, str] = {}
        if user_input is not None:
            password = user_input.get(CONF_PASSWORD) or ""
            session = async_get_clientsession(self.hass)
            api = MobileSensorApi(
                host=self._host,
                port=self._port,
                password=password or None,
                session=session,
            )
            try:
                device = await api.get_device()
            except AuthError:
                errors["base"] = "invalid_auth"
            except ConnectError:
                errors["base"] = "cannot_connect"
            except HttpError as err:
                _LOGGER.warning("Probe HTTP error: %s", err)
                errors["base"] = "unknown"
            else:
                # Stable device ID is the right unique_id; double-check we
                # aren't re-adding an already-configured phone.
                await self.async_set_unique_id(device.device_id)
                self._abort_if_unique_id_configured(
                    updates={CONF_HOST: self._host, CONF_PORT: self._port}
                )

                webhook_id = ha_webhook.async_generate_id()
                title = device.device_name or self._host
                return self.async_create_entry(
                    title=title,
                    data={
                        CONF_HOST: self._host,
                        CONF_PORT: self._port,
                        CONF_PASSWORD: password,
                        CONF_DEVICE_ID: device.device_id,
                        CONF_DEVICE_NAME: device.device_name,
                        CONF_MODEL: device.model,
                        CONF_SW_VERSION: device.sw_version,
                        CONF_WEBHOOK_ID: webhook_id,
                    },
                )

        schema = vol.Schema(
            {
                vol.Optional(CONF_PASSWORD, default=""): str,
            }
        )
        placeholders = {"host": f"{self._host}:{self._port}"}
        return self.async_show_form(
            step_id="auth",
            data_schema=schema,
            errors=errors,
            description_placeholders=placeholders,
        )
