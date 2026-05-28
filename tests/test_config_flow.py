"""Tests for the mobileSensor config flow."""

from __future__ import annotations

from ipaddress import IPv4Address
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    SOURCE_ZEROCONF,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.mobilesensor.api import AuthError, ConnectError, DeviceInfo
from custom_components.mobilesensor.const import (
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_MODEL,
    CONF_SW_VERSION,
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
    with (
        patch("custom_components.mobilesensor.config_flow.MobileSensorApi") as mock_api_cls,
        patch("custom_components.mobilesensor.async_setup_entry", return_value=True),
    ):
        mock_api_cls.return_value.get_device = AsyncMock(return_value=_make_device())

        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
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
        await hass.async_block_till_done()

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

        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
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
        mock_api_cls.return_value.get_device = AsyncMock(side_effect=ConnectError("down"))

        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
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

    with (
        patch("custom_components.mobilesensor.config_flow.MobileSensorApi") as mock_api_cls,
        patch("custom_components.mobilesensor.async_setup_entry", return_value=True),
    ):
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
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == "192.168.1.42"
    assert result["data"][CONF_DEVICE_ID] == "abc-123"


def _existing_entry(hass: HomeAssistant, password: str = "old") -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="abc-123",
        title="Pixel 7",
        data={
            CONF_HOST: "192.168.1.5",
            CONF_PORT: 8080,
            CONF_PASSWORD: password,
            CONF_DEVICE_ID: "abc-123",
            CONF_DEVICE_NAME: "Pixel 7",
            CONF_MODEL: "Pixel 7",
            CONF_SW_VERSION: "0.2.0",
            CONF_WEBHOOK_ID: "whid",
        },
    )
    entry.add_to_hass(hass)
    return entry


# Reload (triggered by async_update_reload_and_abort) is stubbed in each flow
# test so they stay focused on the flow itself, not a full integration setup.


async def test_reauth_updates_password(hass: HomeAssistant) -> None:
    """A 401-triggered reauth re-probes and rewrites the stored password."""
    entry = _existing_entry(hass)

    with (
        patch("custom_components.mobilesensor.config_flow.MobileSensorApi") as mock_api_cls,
        patch("custom_components.mobilesensor.async_setup_entry", return_value=True),
        patch("custom_components.mobilesensor.async_unload_entry", return_value=True),
    ):
        mock_api_cls.return_value.get_device = AsyncMock(return_value=_make_device())

        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id},
            data=entry.data,
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "reauth_confirm"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PASSWORD: "new-pass"}
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == "new-pass"


async def test_reauth_wrong_password_shows_error(hass: HomeAssistant) -> None:
    """A still-wrong password keeps the reauth form with invalid_auth."""
    entry = _existing_entry(hass)

    with patch("custom_components.mobilesensor.config_flow.MobileSensorApi") as mock_api_cls:
        mock_api_cls.return_value.get_device = AsyncMock(side_effect=AuthError("nope"))

        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id},
            data=entry.data,
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PASSWORD: "still-wrong"}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_reauth_aborts_on_device_mismatch(hass: HomeAssistant) -> None:
    """If a different phone answers at the address, reauth refuses to rebind."""
    entry = _existing_entry(hass)

    with patch("custom_components.mobilesensor.config_flow.MobileSensorApi") as mock_api_cls:
        mock_api_cls.return_value.get_device = AsyncMock(
            return_value=_make_device(device_id="some-other-phone")
        )

        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id},
            data=entry.data,
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PASSWORD: "whatever"}
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "device_mismatch"


async def test_reconfigure_updates_connection(hass: HomeAssistant) -> None:
    """Reconfigure rewrites host/port/password for the same phone."""
    entry = _existing_entry(hass)

    with (
        patch("custom_components.mobilesensor.config_flow.MobileSensorApi") as mock_api_cls,
        patch("custom_components.mobilesensor.async_setup_entry", return_value=True),
        patch("custom_components.mobilesensor.async_unload_entry", return_value=True),
    ):
        mock_api_cls.return_value.get_device = AsyncMock(return_value=_make_device())

        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "reconfigure"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: "192.168.1.99", CONF_PORT: 9090, CONF_PASSWORD: "p"},
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_HOST] == "192.168.1.99"
    assert entry.data[CONF_PORT] == 9090
    assert entry.data[CONF_PASSWORD] == "p"


async def test_reconfigure_cannot_connect(hass: HomeAssistant) -> None:
    """A connection failure keeps the reconfigure form with cannot_connect."""
    entry = _existing_entry(hass)

    with patch("custom_components.mobilesensor.config_flow.MobileSensorApi") as mock_api_cls:
        mock_api_cls.return_value.get_device = AsyncMock(side_effect=ConnectError("down"))

        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: "192.168.1.99", CONF_PORT: 9090, CONF_PASSWORD: "p"},
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
