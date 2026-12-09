"""Shared entity base for the Samsung Tizen TV integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TizenCoordinator


class TizenEntity(CoordinatorEntity[TizenCoordinator]):
    """Base class: one device per TV, never unavailable just because the TV is off."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: TizenCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._udn = coordinator.config_entry.unique_id or coordinator.host
        self._attr_unique_id = f"{self._udn}_{key}"

    @property
    def device_info(self) -> DeviceInfo:
        """Describe the TV (identity survives the TV being off)."""
        info = self.coordinator.device_info
        entry = self.coordinator.config_entry
        connections = set()
        if info and info.mac:
            connections.add((CONNECTION_NETWORK_MAC, info.mac))
        return DeviceInfo(
            identifiers={(DOMAIN, self._udn)},
            connections=connections,
            manufacturer="Samsung",
            model=info.model if info else None,
            model_id=info.model_code if info else None,
            name=entry.title,
            sw_version=info.api_version if info else None,
        )

    @property
    def available(self) -> bool:
        """Entities stay available when the TV is off; the media player reads ``off``."""
        return True
