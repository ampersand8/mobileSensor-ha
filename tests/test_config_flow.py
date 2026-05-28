"""Tests for the mobileSensor config flow."""

from __future__ import annotations

from ipaddress import IPv4Address
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_USER, SOURCE_ZEROCONF
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from custom_components.mobilesensor.api import AuthError, ConnectError, DeviceInfo
from custom_components.mobilesensor.const import (
    CONF_DEVICE_ID,
    CONF_WEBHOOK_ID,
    DOMAIN,
)


def _make_device(
    device_id: str = "abc-123",
    name: str = "Pixel 7",
    model: str = "Pixel 7",
    sw_version: str = "0.2.0",
) -> DeviceInfo:
    return DeviceInfo(
        device_id=device_id,
        device_name=name,
        model=model,
        sw_version=sw_version,
    )


async def test_user_flow_happy_path(hass: HomeAssistant) -> None:
    """Manual host/port + blank password creates an entry with a webhook id."""
    with patch(
        "custom_components.mobilesensor.config_flow.MobileSensorApi",
    ) as mock_api_cls:
        mock_api_cls.return_value.get_device = AsyncMock(return_value=_make_device())

        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "user"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "192.168.1.5", CONF_PORT: 8080}
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "auth"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PASSWORD: ""}
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Pixel 7"
    data = result["data"]
    assert data[CONF_HOST] == "192.168.1.5"
    assert data[CONF_PORT] == 8080
    assert data[CONF_DEVICE_ID] == "abc-123"
    assert data[CONF_WEBHOOK_ID]  # generated, non-empty


async def test_user_flow_wrong_password(hass: HomeAssistant) -> None:
    """A 401 surfaces as invalid_auth on the auth step."""
    with patch(
        "custom_components.mobilesensor.config_flow.MobileSensorApi",
    ) as mock_api_cls:
        mock_api_cls.return_value.get_device = AsyncMock(side_effect=AuthError("nope"))

        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "192.168.1.5", CONF_PORT: 8080}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PASSWORD: "wrong"}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "auth"
    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_flow_cannot_connect(hass: HomeAssistant) -> None:
    """A connection failure surfaces as cannot_connect on the auth step."""
    with patch(
        "custom_components.mobilesensor.config_flow.MobileSensorApi",
    ) as mock_api_cls:
        mock_api_cls.return_value.get_device = AsyncMock(
            side_effect=ConnectError("down")
        )

        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "192.168.1.5", CONF_PORT: 8080}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PASSWORD: ""}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_zeroconf_flow_happy_path(hass: HomeAssistant) -> None:
    """A zeroconf discovery prefills host and dives straight into auth."""
    discovery = ZeroconfServiceInfo(
        ip_address=IPv4Address("192.168.1.42"),
        ip_addresses=[IPv4Address("192.168.1.42")],
        port=8080,
        hostname="phone.local.",
        type="_mobilesensor._tcp.local.",
        name="mobileSensor-Pixel7._mobilesensor._tcp.local.",
        properties={"id": "abc-123", "name": "Pixel 7", "ver": "0.2.0"},
    )

    with patch(
        "custom_components.mobilesensor.config_flow.MobileSensorApi",
    ) as mock_api_cls:
        mock_api_cls.return_value.get_device = AsyncMock(return_value=_make_device())

        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_ZEROCONF}, data=discovery
        )
        # Zeroconf step jumps straight into the auth form.
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "auth"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PASSWORD: ""}
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == "192.168.1.42"
    assert result["data"][CONF_DEVICE_ID] == "abc-123"
