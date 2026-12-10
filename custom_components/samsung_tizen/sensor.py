"""Sensors: input, app on screen, running apps, power state, DLNA transport."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event

from . import TizenConfigEntry
from .const import CONF_INPUT_ENTITY
from .entity import TizenEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: TizenConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the sensors."""
    c = entry.runtime_data
    async_add_entities(
        [
            TizenInput(c),
            TizenActiveApp(c),
            TizenRunningApps(c),
            TizenPowerState(c),
            TizenTransport(c),
        ]
    )


class TizenInput(TizenEntity, SensorEntity):
    """What the TV is showing: an app, the selected input, or ``External input``."""

    _attr_translation_key = "input"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "input")

    async def async_added_to_hass(self) -> None:
        """Follow the optional input entity so a source change shows at once."""
        await super().async_added_to_hass()
        entity_id = self.coordinator.config_entry.options.get(CONF_INPUT_ENTITY)
        if entity_id:

            @callback
            def _changed(_event: Event[EventStateChangedData]) -> None:
                self.async_write_ha_state()

            self.async_on_remove(async_track_state_change_event(self.hass, [entity_id], _changed))

    @property
    def native_value(self) -> str:
        """Input name, or ``off``."""
        return self.coordinator.current_input() or "off"


class TizenActiveApp(TizenEntity, SensorEntity):
    """Name of the app on screen, or ``none``."""

    _attr_translation_key = "active_app"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "active_app")

    @property
    def native_value(self) -> str:
        """App name, or ``none`` on an input or live TV, ``off`` when the TV is off."""
        data = self.coordinator.data
        if not data or not data.is_on:
            return "off"
        app = data.visible_app
        return app.name if app else "none"

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        """App id."""
        data = self.coordinator.data
        app = data.visible_app if data and data.is_on else None
        return {"app_id": app.app_id if app else None}


class TizenRunningApps(TizenEntity, SensorEntity):
    """How many tracked apps are running (visible or in the background)."""

    _attr_translation_key = "running_apps"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "running_apps")

    @property
    def native_value(self) -> int:
        """Count."""
        data = self.coordinator.data
        return len(data.running_apps) if data and data.is_on else 0

    @property
    def extra_state_attributes(self) -> dict[str, list[str]]:
        """Names."""
        data = self.coordinator.data
        return {"apps": [a.name for a in data.running_apps] if data and data.is_on else []}


class TizenPowerState(TizenEntity, SensorEntity):
    """Raw ``PowerState`` the TV reports (on, standby) or ``off`` when unreachable."""

    _attr_translation_key = "power_state"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "power_state")

    @property
    def native_value(self) -> str:
        """Power state."""
        data = self.coordinator.data
        if not data or not data.reachable:
            return "off"
        return data.power_state.lower()


class TizenTransport(TizenEntity, SensorEntity):
    """DLNA cast state."""

    _attr_translation_key = "dlna_state"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "dlna_state")

    @property
    def native_value(self) -> str | None:
        """Transport state."""
        data = self.coordinator.data
        return data.transport.state.lower() if data and data.transport else None
