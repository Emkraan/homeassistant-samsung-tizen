"""UPnP/DLNA client for the TV's media renderer on port 9197 (no authentication)."""

from __future__ import annotations

import asyncio
import xml.etree.ElementTree as ET
from html import escape
from typing import Any

import aiohttp

from .errors import TizenConnectionError, TizenResponseError
from .models import AudioState, TransportInfo

DEFAULT_PORT = 9197
RENDERING = ("RenderingControl", "/upnp/control/RenderingControl1")
TRANSPORT = ("AVTransport", "/upnp/control/AVTransport1")
ASPECT_RATIOS = ("Default", "FitScreen")


def build_envelope(service: str, action: str, args: list[tuple[str, Any]]) -> str:
    """Build the SOAP request body for one action."""
    urn = f"urn:schemas-upnp-org:service:{service}:1"
    body = "".join(f"<{k}>{escape(str(v), quote=False)}</{k}>" for k, v in args)
    return (
        '<?xml version="1.0"?>'
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
        's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
        f'<s:Body><u:{action} xmlns:u="{urn}">{body}</u:{action}></s:Body></s:Envelope>'
    )


def parse_response(text: str) -> dict[str, str]:
    """Return the output arguments of a SOAP response as a dict."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError as err:
        raise TizenResponseError("UPnP reply was not XML") from err
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag.endswith("Response"):
            return {child.tag.rsplit("}", 1)[-1]: (child.text or "") for child in element}
    raise TizenResponseError("UPnP reply had no response element")


def build_didl(uri: str, title: str, upnp_class: str, mime: str) -> str:
    """Build the DIDL-Lite metadata the TV wants with a media URI."""
    return (
        '<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/">'
        f'<item id="0" parentID="0" restricted="1"><dc:title>{escape(title, quote=False)}</dc:title>'
        f"<upnp:class>{upnp_class}</upnp:class>"
        f'<res protocolInfo="http-get:*:{mime}:*">{escape(uri, quote=False)}</res></item>'
        "</DIDL-Lite>"
    )


class TizenUpnp:
    """Volume, mute, aspect ratio and DLNA transport control."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        *,
        port: int = DEFAULT_PORT,
        timeout: float = 6.0,
    ) -> None:
        self._session = session
        self._base = f"http://{host}:{port}"
        self._timeout = aiohttp.ClientTimeout(total=timeout)

    async def _call(
        self, svc: tuple[str, str], action: str, args: list[tuple[str, Any]] | None = None
    ) -> dict[str, str]:
        service, path = svc
        headers = {
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPACTION": f'"urn:schemas-upnp-org:service:{service}:1#{action}"',
        }
        body = build_envelope(service, action, args or [])
        try:
            async with self._session.post(
                f"{self._base}{path}", data=body.encode(), headers=headers, timeout=self._timeout
            ) as resp:
                text = await resp.text()
                if resp.status != 200:
                    raise TizenResponseError(f"{action} answered HTTP {resp.status}: {text[:120]}")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise TizenConnectionError(f"{action}: {err!r}") from err
        return parse_response(text)

    # RenderingControl

    async def audio(self) -> AudioState:
        """Return volume and mute in one go."""
        ident = [("InstanceID", 0), ("Channel", "Master")]
        volume, mute = await asyncio.gather(
            self._call(RENDERING, "GetVolume", ident), self._call(RENDERING, "GetMute", ident)
        )
        return AudioState(
            volume=int(volume.get("CurrentVolume", "0") or 0),
            muted=mute.get("CurrentMute", "0").strip() == "1",
        )

    async def set_volume(self, level: int) -> None:
        """Set the volume, 0 to 100."""
        level = max(0, min(100, int(level)))
        await self._call(
            RENDERING,
            "SetVolume",
            [("InstanceID", 0), ("Channel", "Master"), ("DesiredVolume", level)],
        )

    async def set_mute(self, muted: bool) -> None:
        """Mute or unmute."""
        await self._call(
            RENDERING,
            "SetMute",
            [("InstanceID", 0), ("Channel", "Master"), ("DesiredMute", int(muted))],
        )

    async def aspect_ratio(self) -> str:
        """Return the current aspect ratio setting."""
        out = await self._call(RENDERING, "X_GetAspectRatio", [("InstanceID", 0)])
        return out.get("AspectRatio", "")

    async def set_aspect_ratio(self, value: str) -> None:
        """Set the aspect ratio (Default or FitScreen)."""
        await self._call(RENDERING, "X_SetAspectRatio", [("InstanceID", 0), ("AspectRatio", value)])

    async def captions(self) -> tuple[str, str]:
        """Return (available, enabled) caption lists."""
        out = await self._call(RENDERING, "X_GetCaptionState", [("InstanceID", 0)])
        return out.get("Captions", ""), out.get("EnabledCaptions", "")

    # AVTransport

    async def transport(self) -> TransportInfo:
        """Return the DLNA transport state and position."""
        ident = [("InstanceID", 0)]
        info, pos = await asyncio.gather(
            self._call(TRANSPORT, "GetTransportInfo", ident),
            self._call(TRANSPORT, "GetPositionInfo", ident),
        )
        return TransportInfo(
            state=info.get("CurrentTransportState", ""),
            status=info.get("CurrentTransportStatus", ""),
            uri=pos.get("TrackURI", ""),
            duration=pos.get("TrackDuration", ""),
            position=pos.get("RelTime", ""),
        )

    async def play_uri(
        self, uri: str, *, title: str = "Home Assistant", upnp_class: str, mime: str
    ) -> None:
        """Cast a media URL to the TV and start playing it."""
        didl = build_didl(uri, title, upnp_class, mime)
        await self._call(
            TRANSPORT,
            "SetAVTransportURI",
            [("InstanceID", 0), ("CurrentURI", uri), ("CurrentURIMetaData", didl)],
        )
        await self.play()

    async def play(self) -> None:
        """Resume or start DLNA playback."""
        await self._call(TRANSPORT, "Play", [("InstanceID", 0), ("Speed", 1)])

    async def pause(self) -> None:
        """Pause DLNA playback."""
        await self._call(TRANSPORT, "Pause", [("InstanceID", 0)])

    async def stop(self) -> None:
        """Stop DLNA playback."""
        await self._call(TRANSPORT, "Stop", [("InstanceID", 0)])

    async def seek(self, position: str) -> None:
        """Seek to ``H:MM:SS`` in the current item."""
        await self._call(
            TRANSPORT, "Seek", [("InstanceID", 0), ("Unit", "REL_TIME"), ("Target", position)]
        )

    async def next(self) -> None:
        """Skip to the next queued item."""
        await self._call(TRANSPORT, "Next", [("InstanceID", 0)])

    async def previous(self) -> None:
        """Go back to the previous item."""
        await self._call(TRANSPORT, "Previous", [("InstanceID", 0)])
