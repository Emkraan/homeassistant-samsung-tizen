"""Client library for Samsung Tizen TVs (REST, UPnP, WebSocket remote and IP Control)."""

from .apps import load_catalog, parse_extra_apps
from .errors import (
    TizenAuthError,
    TizenConnectionError,
    TizenError,
    TizenPairingTimeout,
    TizenResponseError,
)
from .ipcontrol import INPUTS, TizenIpControl, pair_ip_control
from .keys import KEY_ALIASES, KNOWN_KEYS, normalise_key
from .models import AppStatus, AudioState, DeviceInfo, TransportInfo
from .remote import TizenRemote, pair
from .rest import TizenRest, parse_device_info
from .upnp import ASPECT_RATIOS, TizenUpnp
from .wol import normalise_mac, send_magic_packet

__all__ = [
    "ASPECT_RATIOS",
    "INPUTS",
    "KEY_ALIASES",
    "KNOWN_KEYS",
    "AppStatus",
    "AudioState",
    "DeviceInfo",
    "TizenAuthError",
    "TizenConnectionError",
    "TizenError",
    "TizenIpControl",
    "TizenPairingTimeout",
    "TizenRemote",
    "TizenResponseError",
    "TizenRest",
    "TizenUpnp",
    "TransportInfo",
    "load_catalog",
    "normalise_key",
    "normalise_mac",
    "pair",
    "pair_ip_control",
    "parse_device_info",
    "parse_extra_apps",
    "send_magic_packet",
]
