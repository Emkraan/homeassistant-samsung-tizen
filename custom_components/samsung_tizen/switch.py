"""Switch: mute."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TizenConfigEntry
from .entity import TizenEntity
from .tizenapi import TizenError

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: TizenConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the mute switch."""
    async_add_entities([TizenMute(entry.runtime_data)])


class TizenMute(TizenEntity, SwitchEntity):
    """Mute on or off."""

    _attr_translation_key = "mute"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "mute")

    @property
    def is_on(self) -> bool | None:
        """Muted."""
        data = self.coordinator.data
        return data.audio.muted if data and data.is_on and data.audio else None

    async def _set(self, muted: bool) -> None:
        try:
            await self.coordinator.upnp.set_mute(muted)
        except TizenError as err:
            raise HomeAssistantError(f"Samsung TV: {err}") from err
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Mute."""
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Unmute."""
        await self._set(False)
