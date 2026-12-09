"""Wake-on-LAN magic packet sender."""

from __future__ import annotations

import asyncio
import re

_MAC_RE = re.compile(r"^[0-9a-f]{2}([:-]?[0-9a-f]{2}){5}$", re.IGNORECASE)


def normalise_mac(mac: str) -> str:
    """Return the MAC as lower case colon separated hex, or raise ValueError."""
    if not _MAC_RE.match(mac.strip()):
        raise ValueError(f"not a MAC address: {mac!r}")
    digits = re.sub(r"[^0-9a-f]", "", mac.lower())
    return ":".join(digits[i : i + 2] for i in range(0, 12, 2))


def magic_packet(mac: str) -> bytes:
    """Build the 102 byte magic packet for a MAC address."""
    raw = bytes.fromhex(normalise_mac(mac).replace(":", ""))
    return b"\xff" * 6 + raw * 16


async def send_magic_packet(mac: str, *, broadcast: str = "255.255.255.255") -> None:
    """Send the packet to UDP ports 9 and 7 on the broadcast address."""
    packet = magic_packet(mac)
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(
        asyncio.DatagramProtocol, family=2, allow_broadcast=True, local_addr=("0.0.0.0", 0)
    )
    try:
        for port in (9, 7):
            transport.sendto(packet, (broadcast, port))
    finally:
        transport.close()
