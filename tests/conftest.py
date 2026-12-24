"""Fixtures: a fake TV behind the three clients."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.samsung_tizen.const import DOMAIN
from custom_components.samsung_tizen.tizenapi import (
    AppStatus,
    AudioState,
    TransportInfo,
    parse_device_info,
)

from .test_library import PAYLOAD

UDN = "00000000-0000-4000-8000-000000000001"


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Allow custom_components to load."""


@pytest.fixture
def entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=UDN,
        title="Living Room TV",
        data={"host": "10.0.0.5", "token": "123", "mac": "aa:bb:cc:dd:ee:01", "name": "TV"},
    )


@pytest.fixture
def tv():
    """Patch the clients; ``tv.on`` flips the fake TV."""
    state = {"on": True, "app": "YouTube"}

    async def device_info():
        if not state["on"]:
            from custom_components.samsung_tizen.tizenapi import TizenConnectionError

            raise TizenConnectionError("off")
        if state.get("standby_polls", 0) > 0:
            state["standby_polls"] -= 1
            payload = {**PAYLOAD, "device": {**PAYLOAD["device"], "PowerState": "standby"}}
            return parse_device_info(payload)
        if state.get("standby"):
            payload = {**PAYLOAD, "device": {**PAYLOAD["device"], "PowerState": "standby"}}
            return parse_device_info(payload)
        return parse_device_info(PAYLOAD)

    async def app_status(app_id):
        if app_id != "111299001912":
            return None
        return AppStatus(app_id, "YouTube", True, state["app"] == "YouTube", "1")

    with (
        patch("custom_components.samsung_tizen.TizenRest.device_info", side_effect=device_info),
        patch(
            "custom_components.samsung_tizen.coordinator.TizenRest.app_status",
            side_effect=app_status,
        ),
        patch(
            "custom_components.samsung_tizen.TizenUpnp.audio",
            new=AsyncMock(return_value=AudioState(24, False)),
        ),
        patch(
            "custom_components.samsung_tizen.TizenUpnp.aspect_ratio",
            new=AsyncMock(return_value="Default"),
        ),
        patch(
            "custom_components.samsung_tizen.TizenUpnp.transport",
            new=AsyncMock(return_value=TransportInfo("NO_MEDIA_PRESENT", "OK", "", "", "")),
        ),
        patch("custom_components.samsung_tizen.TizenRemote.connect", new=AsyncMock()),
        patch("custom_components.samsung_tizen.TizenRemote.send_key", new=AsyncMock()) as key,
        patch(
            "custom_components.samsung_tizen.coordinator.TizenCoordinator._tcp_up",
            new=AsyncMock(return_value=True),
        ),
    ):
        state["send_key"] = key
        yield state


@pytest.fixture
def ip_entry() -> MockConfigEntry:
    """A TV with IP Control paired."""
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=UDN,
        title="Living Room TV",
        data={
            "host": "10.0.0.5",
            "token": "123",
            "mac": "aa:bb:cc:dd:ee:01",
            "name": "TV",
            "ip_control_token": "abc",
            "ip_control_port": 1516,
        },
    )
