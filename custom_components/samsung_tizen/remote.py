"""Remote entity: send_command with key names."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

from homeassistant.components.remote import ATTR_DELAY_SECS, ATTR_NUM_REPEATS, RemoteEntity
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
    """Add the remote."""
    async_add_entities([TizenRemoteEntity(entry.runtime_data)])


class TizenRemoteEntity(TizenEntity, RemoteEntity):
    """Send remote keys; on/off follow the TV."""

    _attr_translation_key = "remote"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "remote")

    @property
    def is_on(self) -> bool:
        """TV awake."""
        return bool(self.coordinator.data and self.coordinator.data.is_on)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Wake the TV through the media player."""
        await self.hass.services.async_call(
            "media_player",
            "turn_on",
            {"entity_id": self._player_entity_id()},
            blocking=True,
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Power off through the media player."""
        await self.hass.services.async_call(
            "media_player",
            "turn_off",
            {"entity_id": self._player_entity_id()},
            blocking=True,
        )

    def _player_entity_id(self) -> str:
        from homeassistant.helpers import entity_registry as er

        reg = er.async_get(self.hass)
        eid = reg.async_get_entity_id(
            "media_player", self.platform.platform_name, f"{self._udn}_media_player"
        )
        if not eid:
            raise HomeAssistantError("media player entity not found")
        return eid

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        """Send keys, honoring repeats and delay."""
        repeats = kwargs.get(ATTR_NUM_REPEATS, 1)
        delay = kwargs.get(ATTR_DELAY_SECS, 0.4)
        for _ in range(repeats):
            for key in command:
                try:
                    await self.coordinator.remote.send_key(key)
                except TizenError as err:
                    raise HomeAssistantError(f"Samsung TV: {err}") from err
                await asyncio.sleep(delay)
