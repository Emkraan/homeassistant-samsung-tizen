"""Number: volume as a slider."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity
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
    """Add the volume number."""
    async_add_entities([TizenVolume(entry.runtime_data)])


class TizenVolume(TizenEntity, NumberEntity):
    """Volume 0 to 100."""

    _attr_translation_key = "volume"
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "volume")

    @property
    def native_value(self) -> float | None:
        """Volume."""
        data = self.coordinator.data
        return data.audio.volume if data and data.is_on and data.audio else None

    async def async_set_native_value(self, value: float) -> None:
        """Set volume."""
        try:
            await self.coordinator.upnp.set_volume(int(value))
        except TizenError as err:
            raise HomeAssistantError(f"Samsung TV: {err}") from err
        await self.coordinator.async_request_refresh()
