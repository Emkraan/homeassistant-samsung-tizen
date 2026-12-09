"""Authenticated WebSocket remote for the TV (port 8002), with pairing."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
from typing import Any

import aiohttp

from .errors import TizenAuthError, TizenConnectionError, TizenPairingTimeout
from .keys import normalise_key

_LOGGER = logging.getLogger(__name__)

DEFAULT_PORT = 8002
CONNECT_EVENT = "ms.channel.connect"
UNAUTHORIZED_EVENT = "ms.channel.unauthorized"
TIMEOUT_EVENT = "ms.channel.timeout"
PAIRING_WAIT = 45.0


def _b64(value: str) -> str:
    return base64.b64encode(value.encode()).decode()


def _url(host: str, port: int, name: str, token: str | None) -> str:
    base = f"wss://{host}:{port}/api/v2/channels/samsung.remote.control?name={_b64(name)}"
    return f"{base}&token={token}" if token else base


def extract_token(message: dict[str, Any], name: str) -> str | None:
    """Pull the pairing token out of a ``ms.channel.connect`` message."""
    data = message.get("data") or {}
    token = data.get("token")
    if token:
        return str(token)
    for client in data.get("clients") or []:
        attrs = client.get("attributes") or {}
        if attrs.get("name") == _b64(name) and attrs.get("token"):
            return str(attrs["token"])
    return None


async def pair(
    session: aiohttp.ClientSession,
    host: str,
    *,
    name: str,
    port: int = DEFAULT_PORT,
    wait: float = PAIRING_WAIT,
) -> str:
    """Ask the TV to pair and return the token once the user accepts on screen."""
    try:
        async with session.ws_connect(_url(host, port, name, None), timeout=wait) as ws:
            while True:
                msg = await ws.receive(timeout=wait)
                if msg.type != aiohttp.WSMsgType.TEXT:
                    raise TizenConnectionError("pairing socket closed")
                event = json.loads(msg.data)
                kind = event.get("event")
                if kind == CONNECT_EVENT:
                    token = extract_token(event, name)
                    if token:
                        return token
                    raise TizenAuthError("TV paired but sent no token")
                if kind == UNAUTHORIZED_EVENT:
                    raise TizenAuthError("pairing was denied on the TV")
                if kind == TIMEOUT_EVENT:
                    raise TizenPairingTimeout("pairing prompt timed out")
    except TimeoutError as err:
        raise TizenPairingTimeout("nobody accepted the prompt on the TV") from err
    except (aiohttp.ClientError, OSError) as err:
        raise TizenConnectionError(f"pairing: {err!r}") from err


class TizenRemote:
    """A self-healing remote: connects on demand and reconnects after any drop."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        token: str,
        *,
        name: str = "Home Assistant",
        port: int = DEFAULT_PORT,
        timeout: float = 8.0,
    ) -> None:
        self._session = session
        self._host = host
        self._token = token
        self._name = name
        self._port = port
        self._timeout = timeout
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._reader: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    @property
    def connected(self) -> bool:
        """True while a socket is open."""
        return self._ws is not None and not self._ws.closed

    @property
    def token(self) -> str:
        """The pairing token in use."""
        return self._token

    async def _open(self) -> None:
        try:
            ws = await self._session.ws_connect(
                _url(self._host, self._port, self._name, self._token),
                timeout=self._timeout,
                heartbeat=30,
            )
            msg = await ws.receive(timeout=self._timeout)
        except (aiohttp.ClientError, OSError, TimeoutError) as err:
            raise TizenConnectionError(f"remote connect: {err!r}") from err
        if msg.type != aiohttp.WSMsgType.TEXT:
            await ws.close()
            raise TizenConnectionError("remote closed during handshake")
        event = json.loads(msg.data)
        if event.get("event") != CONNECT_EVENT:
            await ws.close()
            if event.get("event") in (UNAUTHORIZED_EVENT, TIMEOUT_EVENT):
                raise TizenAuthError("the TV rejected the pairing token")
            raise TizenConnectionError(f"unexpected handshake: {event.get('event')}")
        self._ws = ws
        self._reader = asyncio.create_task(self._drain(ws))

    async def _drain(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        """Read and discard pushed events so the socket stays healthy."""
        with contextlib.suppress(Exception):
            async for _ in ws:
                pass

    async def close(self) -> None:
        """Close the socket and stop the reader."""
        reader, self._reader = self._reader, None
        ws, self._ws = self._ws, None
        if reader:
            reader.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await reader
        if ws and not ws.closed:
            with contextlib.suppress(Exception):
                await ws.close()

    async def connect(self) -> None:
        """Open the socket now (verifies the token); a no-op when already open."""
        async with self._lock:
            if not self.connected:
                await self.close()
                await self._open()

    async def _send(self, payload: dict[str, Any]) -> None:
        async with self._lock:
            for attempt in (1, 2):
                if not self.connected:
                    await self.close()
                    await self._open()
                try:
                    assert self._ws is not None
                    await self._ws.send_json(payload)
                except (aiohttp.ClientError, ConnectionError, OSError) as err:
                    await self.close()
                    if attempt == 2:
                        raise TizenConnectionError(f"remote send: {err!r}") from err
                else:
                    return

    async def send_key(self, key: str, *, hold: float = 0.0) -> None:
        """Click a key, or hold it for ``hold`` seconds."""
        name = normalise_key(key)
        if hold > 0:
            await self._send(self._key("Press", name))
            await asyncio.sleep(hold)
            await self._send(self._key("Release", name))
        else:
            await self._send(self._key("Click", name))

    @staticmethod
    def _key(cmd: str, key: str) -> dict[str, Any]:
        return {
            "method": "ms.remote.control",
            "params": {
                "Cmd": cmd,
                "DataOfCmd": key,
                "Option": "false",
                "TypeOfRemote": "SendRemoteKey",
            },
        }

    async def send_text(self, text: str) -> None:
        """Type text into a field that has the on-screen keyboard open."""
        await self._send(
            {
                "method": "ms.remote.control",
                "params": {
                    "Cmd": _b64(text),
                    "DataOfCmd": "base64",
                    "TypeOfRemote": "SendInputString",
                },
            }
        )

    async def move_pointer(self, x: int, y: int) -> None:
        """Move the pointer by a relative offset (touchpad style)."""
        await self._send(
            {
                "method": "ms.remote.control",
                "params": {
                    "Cmd": "Move",
                    "Position": {
                        "x": x,
                        "y": y,
                        "Time": str(int(asyncio.get_running_loop().time() * 1000)),
                    },
                    "TypeOfRemote": "ProcessMouseDevice",
                },
            }
        )
