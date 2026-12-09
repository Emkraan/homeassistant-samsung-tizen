"""Buttons for common remote keys."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TizenConfigEntry
from .entity import TizenEntity
from .tizenapi import TizenError

PARALLEL_UPDATES = 1

BUTTONS = {
    "home": "KEY_HOME",
    "back": "KEY_RETURN",
    "source": "KEY_SOURCE",
    "hdmi": "KEY_HDMI",
    "menu": "KEY_MENU",
}


async def async_setup_entry(
    hass: HomeAssistant, entry: TizenConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add key buttons."""
    async_add_entities(TizenKeyButton(entry.runtime_data, k, v) for k, v in BUTTONS.items())


class TizenKeyButton(TizenEntity, ButtonEntity):
    """Press a remote key."""

    def __init__(self, coordinator, key: str, code: str) -> None:
        super().__init__(coordinator, f"key_{key}")
        self._code = code
        self._attr_translation_key = f"key_{key}"

    async def async_press(self) -> None:
        """Send the key."""
        try:
            await self.coordinator.remote.send_key(self._code)
        except TizenError as err:
            raise HomeAssistantError(f"Samsung TV: {err}") from err
