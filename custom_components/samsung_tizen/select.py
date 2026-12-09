"""Select: picture aspect ratio."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TizenConfigEntry
from .entity import TizenEntity
from .tizenapi import ASPECT_RATIOS, TizenError

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: TizenConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the aspect ratio select."""
    async_add_entities([TizenAspectRatio(entry.runtime_data)])


class TizenAspectRatio(TizenEntity, SelectEntity):
    """Aspect ratio for DLNA playback."""

    _attr_translation_key = "aspect_ratio"
    _attr_options = list(ASPECT_RATIOS)

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "aspect_ratio")

    @property
    def current_option(self) -> str | None:
        """Current value."""
        data = self.coordinator.data
        value = data.aspect_ratio if data and data.is_on else None
        return value if value in ASPECT_RATIOS else None

    async def async_select_option(self, option: str) -> None:
        """Apply."""
        try:
            await self.coordinator.upnp.set_aspect_ratio(option)
        except TizenError as err:
            raise HomeAssistantError(f"Samsung TV: {err}") from err
        await self.coordinator.async_request_refresh()
