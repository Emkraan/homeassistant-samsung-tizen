"""Config flow."""

from unittest.mock import AsyncMock, patch

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.samsung_tizen.const import DOMAIN
from custom_components.samsung_tizen.tizenapi import TizenConnectionError, parse_device_info

from .test_library import PAYLOAD


async def test_full_flow(hass):
    with (
        patch(
            "custom_components.samsung_tizen.config_flow.TizenRest.device_info",
            new=AsyncMock(return_value=parse_device_info(PAYLOAD)),
        ),
        patch(
            "custom_components.samsung_tizen.config_flow.pair", new=AsyncMock(return_value="tok")
        ),
        patch("custom_components.samsung_tizen.async_setup_entry", return_value=True),
    ):
        r = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        r = await hass.config_entries.flow.async_configure(
            r["flow_id"], {"host": "10.0.0.5", "name": ""}
        )
        assert r["step_id"] == "pair"
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
        assert r["type"] == FlowResultType.CREATE_ENTRY
        assert r["data"]["token"] == "tok"


async def test_cannot_connect(hass):
    with patch(
        "custom_components.samsung_tizen.config_flow.TizenRest.device_info",
        new=AsyncMock(side_effect=TizenConnectionError("x")),
    ):
        r = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        r = await hass.config_entries.flow.async_configure(
            r["flow_id"], {"host": "1.2.3.4", "name": ""}
        )
        assert r["errors"] == {"base": "cannot_connect"}
