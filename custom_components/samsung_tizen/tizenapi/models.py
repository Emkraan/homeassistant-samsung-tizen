"""Plain data types returned by the Tizen TV client."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    """Identity and capability facts from ``GET :8001/api/v2/``."""

    udn: str
    name: str
    model: str
    model_code: str
    os: str
    power_state: str
    resolution: str
    network_type: str
    mac: str
    api_version: str
    country: str
    language: str
    token_auth: bool
    frame_tv: bool
    developer_mode: bool
    supports: dict[str, str] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def is_on(self) -> bool:
        """True when the TV reports the ``on`` power state."""
        return self.power_state.lower() == "on"


@dataclass(frozen=True, slots=True)
class AppStatus:
    """State of one app from ``GET :8001/api/v2/applications/<id>``."""

    app_id: str
    name: str
    running: bool
    visible: bool
    version: str


@dataclass(frozen=True, slots=True)
class TransportInfo:
    """DLNA renderer transport state."""

    state: str
    status: str
    uri: str
    duration: str
    position: str


@dataclass(frozen=True, slots=True)
class AudioState:
    """Volume and mute from the RenderingControl service."""

    volume: int
    muted: bool
