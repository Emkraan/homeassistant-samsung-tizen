"""Samsung Tizen TV integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import CONF_IP_PORT, CONF_IP_TOKEN, CONF_TOKEN, REMOTE_NAME
from .coordinator import TizenCoordinator
from .tizenapi import (
    TizenAuthError,
    TizenConnectionError,
    TizenIpControl,
    TizenRemote,
    TizenRest,
    TizenUpnp,
    load_catalog,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.MEDIA_PLAYER,
    Platform.REMOTE,
    Platform.SELECT,
    Platform.SENSOR,
]

type TizenConfigEntry = ConfigEntry[TizenCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: TizenConfigEntry) -> bool:
    """Set up a TV. The entry always loads: a dark TV is a snapshot, not a failure."""
    host: str = entry.data[CONF_HOST]
    session = async_get_clientsession(hass, verify_ssl=False)
    remote = TizenRemote(session, host, entry.data[CONF_TOKEN], name=REMOTE_NAME)
    ip_control = None
    if token := entry.data.get(CONF_IP_TOKEN):
        ip_control = TizenIpControl(host, token, port=entry.data[CONF_IP_PORT])
    coordinator = TizenCoordinator(
        hass,
        entry,
        TizenRest(session, host),
        TizenUpnp(session, host),
        remote,
        host,
        await hass.async_add_executor_job(load_catalog),
        ip_control,
    )

    # Only a rejected token stops setup (starts reauth); an unreachable TV does not.
    try:
        info = await coordinator.rest.device_info()
        if info.is_on:
            await remote.connect()  # verifies the token while the TV is awake
    except TizenAuthError as err:
        raise ConfigEntryAuthFailed("the TV rejected the pairing token") from err
    except TizenConnectionError:
        _LOGGER.debug("TV not reachable during setup; it will show as off")

    await coordinator.async_config_entry_first_refresh()
    await coordinator.async_start()
    entry.runtime_data = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    entry.async_on_unload(remote.close)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_options_updated(hass: HomeAssistant, entry: TizenConfigEntry) -> None:
    """Reload when options (extra apps, broadcast address) change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: TizenConfigEntry) -> bool:
    """Unload a TV."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
