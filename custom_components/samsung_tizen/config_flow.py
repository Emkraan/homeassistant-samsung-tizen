"""Config flow: add by host, accept the pairing prompt on the TV, reauth, reconfigure (address, IP Control), options."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    TextSelector,
    TextSelectorConfig,
)

from .const import (
    CONF_BROADCAST,
    CONF_EXTRA_APPS,
    CONF_INPUT_ENTITY,
    CONF_IP_PORT,
    CONF_IP_TOKEN,
    CONF_MAC,
    CONF_TOKEN,
    DEFAULT_BROADCAST,
    DOMAIN,
    REMOTE_NAME,
)
from .tizenapi import (
    TizenAuthError,
    TizenConnectionError,
    TizenError,
    TizenPairingTimeout,
    TizenRest,
    pair,
    pair_ip_control,
)


class SamsungTizenConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a Samsung Tizen TV. The TV must be on while it is first added."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Options: extra app ids and the Wake-on-LAN broadcast address."""
        return SamsungTizenOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the TV address and confirm it answers."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            session = async_get_clientsession(self.hass, verify_ssl=False)
            try:
                info = await TizenRest(session, host).device_info()
            except TizenConnectionError:
                errors["base"] = "cannot_connect"
            except TizenError:
                errors["base"] = "not_samsung"
            else:
                await self.async_set_unique_id(info.udn)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                self._data = {
                    CONF_HOST: host,
                    CONF_NAME: user_input[CONF_NAME].strip() or info.name,
                    CONF_MAC: info.mac,
                }
                if not info.token_auth:
                    return self.async_abort(reason="unsupported")
                return await self.async_step_pair()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST): str,
                    vol.Optional(CONF_NAME, default=""): str,
                }
            ),
            errors=errors,
        )

    async def async_step_pair(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Tell the user to accept the prompt, then wait for the TV to hand over a token."""
        errors: dict[str, str] = {}
        if user_input is not None:
            session = async_get_clientsession(self.hass, verify_ssl=False)
            try:
                token = await pair(session, self._data[CONF_HOST], name=REMOTE_NAME)
            except TizenPairingTimeout:
                errors["base"] = "pairing_timeout"
            except TizenAuthError:
                errors["base"] = "pairing_denied"
            except TizenConnectionError:
                errors["base"] = "cannot_connect"
            else:
                if self.source == SOURCE_REAUTH:
                    return self.async_update_reload_and_abort(
                        self._get_reauth_entry(), data_updates={CONF_TOKEN: token}
                    )
                return self.async_create_entry(
                    title=self._data[CONF_NAME], data={**self._data, CONF_TOKEN: token}
                )
        return self.async_show_form(step_id="pair", data_schema=vol.Schema({}), errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """The TV rejected the stored token: pair again."""
        self._data = dict(entry_data)
        return await self.async_step_pair()

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose what to change."""
        return self.async_show_menu(step_id="reconfigure", menu_options=["ip_control", "address"])

    async def async_step_ip_control(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pair IP Control, which selects and reports the exact input. The TV shows a prompt."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            session = async_get_clientsession(self.hass, verify_ssl=False)
            try:
                token, port = await pair_ip_control(session, entry.data[CONF_HOST])
            except TizenPairingTimeout:
                errors["base"] = "pairing_timeout"
            except TizenConnectionError:
                errors["base"] = "ip_control_unreachable"
            except TizenError:
                errors["base"] = "pairing_denied"
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={CONF_IP_TOKEN: token, CONF_IP_PORT: port},
                    reason="ip_control_paired",
                )
        return self.async_show_form(step_id="ip_control", data_schema=vol.Schema({}), errors=errors)

    async def async_step_address(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the TV address (for example after a DHCP change)."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            session = async_get_clientsession(self.hass, verify_ssl=False)
            try:
                info = await TizenRest(session, host).device_info()
            except TizenError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(info.udn)
                self._abort_if_unique_id_mismatch(reason="wrong_device")
                return self.async_update_reload_and_abort(entry, data_updates={CONF_HOST: host})
        return self.async_show_form(
            step_id="address",
            data_schema=vol.Schema({vol.Required(CONF_HOST, default=entry.data[CONF_HOST]): str}),
            errors=errors,
        )


class SamsungTizenOptionsFlow(OptionsFlow):
    """Extra app ids to track, and the Wake-on-LAN broadcast address."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Edit options."""
        errors: dict[str, str] = {}
        if user_input is not None:
            broadcast = user_input.get(CONF_BROADCAST) or DEFAULT_BROADCAST
            if not errors:
                return self.async_create_entry(
                    data={
                        CONF_EXTRA_APPS: user_input.get(CONF_EXTRA_APPS, ""),
                        CONF_BROADCAST: broadcast,
                        CONF_INPUT_ENTITY: user_input.get(CONF_INPUT_ENTITY) or None,
                    }
                )
        opts = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_EXTRA_APPS, default=opts.get(CONF_EXTRA_APPS, "")
                    ): TextSelector(TextSelectorConfig(multiline=True)),
                    vol.Optional(
                        CONF_INPUT_ENTITY,
                        description={"suggested_value": opts.get(CONF_INPUT_ENTITY)},
                    ): EntitySelector(
                        EntitySelectorConfig(
                            domain=["select", "sensor", "input_select", "media_player"]
                        )
                    ),
                    vol.Optional(
                        CONF_BROADCAST, default=opts.get(CONF_BROADCAST, DEFAULT_BROADCAST)
                    ): str,
                }
            ),
            errors=errors,
        )
