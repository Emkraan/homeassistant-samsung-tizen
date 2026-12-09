"""Binary sensors: reachability and per-app visibility."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TizenConfigEntry
from .entity import TizenEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: TizenConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add reachability and an app-on-screen sensor."""
    coordinator = entry.runtime_data
    async_add_entities([TizenReachable(coordinator), TizenAppOnScreen(coordinator)])


class TizenReachable(TizenEntity, BinarySensorEntity):
    """True while the TV answers on the network."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "reachable"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "reachable")

    @property
    def is_on(self) -> bool:
        """Reachable."""
        return bool(self.coordinator.data and self.coordinator.data.reachable)


class TizenAppOnScreen(TizenEntity, BinarySensorEntity):
    """True while an app (not an HDMI input or live TV) is on screen."""

    _attr_translation_key = "app_on_screen"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "app_on_screen")

    @property
    def is_on(self) -> bool:
        """An app is visible."""
        data = self.coordinator.data
        return bool(data and data.is_on and data.visible_app)
