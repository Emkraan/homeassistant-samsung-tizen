"""Samsung IP Control client: JSON-RPC over HTTPS, the only local API that knows the HDMI input.

The TV exposes it when IP Remote is enabled (Settings, Connection, Network, Expert Settings). It
pairs once with an on-screen prompt and keeps a single access token.
"""

from __future__ import annotations

import asyncio
import json
import ssl
from typing import Any

import aiohttp

from .errors import (
    TizenAuthError,
    TizenConnectionError,
    TizenError,
    TizenPairingTimeout,
    TizenResponseError,
)

#: 2020 and later models, then 2019 and earlier.
PORTS = (1516, 1515)
#: Inputs the TV accepts by name. ``TV`` is the tuner.
INPUTS = ("TV", "HDMI1", "HDMI2", "HDMI3", "HDMI4")
PAIRING_WAIT = 45.0

_PARSE_ERROR = -32700
_UNAUTHORIZED = -32010
#: The TV answers HTTP 400 without an explicit JSON accept header.
_HEADERS = {"Accept": "application/json", "Connection": "close"}
_SSL: ssl.SSLContext | None = None


def _ssl_context() -> ssl.SSLContext:
    """TLS without verification: the certificate is self-signed and older sets use weak keys.

    No CA store is loaded, so building it does not block the event loop.
    """
    global _SSL
    if _SSL is None:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        context.set_ciphers("DEFAULT:@SECLEVEL=0")
        _SSL = context
    return _SSL


def parse_reply(body: str, *, with_token: bool) -> dict[str, Any]:
    """Return ``result``, or raise. Errors come as a JSON-RPC object or as a bare one."""
    try:
        payload = json.loads(body)
    except ValueError as err:
        raise TizenResponseError("IP Control did not return JSON") from err
    if not isinstance(payload, dict):
        raise TizenResponseError("IP Control returned an unexpected reply")
    error = payload.get("error")
    if error is None and "result" not in payload:
        error = payload
    if error is not None:
        code = error.get("code") if isinstance(error, dict) else None
        text = error.get("message") if isinstance(error, dict) else error
        # A rejected token is answered with a bare "Parse error".
        if code == _UNAUTHORIZED or (with_token and code == _PARSE_ERROR):
            raise TizenAuthError(f"IP Control rejected the token: {text}")
        raise TizenResponseError(f"IP Control error {code}: {text}")
    result = payload["result"]
    if not isinstance(result, dict):
        raise TizenResponseError("IP Control returned an unexpected result")
    return result


async def _post(host: str, port: int, payload: dict[str, Any], timeout: float) -> str:
    # The TV closes the connection after every answer. A pooled one (a shared session) looks
    # usable for a moment, and a request sent right after another then fails, so each request
    # gets its own connection.
    connector = aiohttp.TCPConnector(ssl=_ssl_context(), force_close=True)
    try:
        async with (
            aiohttp.ClientSession(connector=connector) as session,
            session.post(
                f"https://{host}:{port}/",
                json=payload,
                headers=_HEADERS,
                timeout=aiohttp.ClientTimeout(total=timeout, connect=min(timeout, 4.0)),
            ) as resp,
        ):
            body = await resp.text()
            if resp.status != 200:
                raise TizenResponseError(f"IP Control answered HTTP {resp.status}")
            return body
    except (aiohttp.ClientError, OSError, TimeoutError) as err:
        raise TizenConnectionError(f"IP Control: {err!r}") from err


async def pair_ip_control(host: str, *, wait: float = PAIRING_WAIT) -> tuple[str, int]:
    """Show the prompt on the TV and return the access token and the port that answered."""
    payload = {"jsonrpc": "2.0", "id": 1, "method": "createAccessToken"}
    for port in PORTS:
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), 4.0)
        except (OSError, TimeoutError):
            continue
        writer.close()
        try:
            body = await _post(host, port, payload, wait)
        except TizenConnectionError as err:
            if isinstance(err.__cause__, TimeoutError):
                raise TizenPairingTimeout("nobody accepted the prompt on the TV") from err
            raise
        try:
            token = parse_reply(body, with_token=False).get("AccessToken")
        except TizenResponseError as err:
            raise TizenAuthError(str(err)) from err
        if not token:
            raise TizenAuthError("the TV sent no access token")
        return str(token), port
    raise TizenConnectionError("IP Control is not reachable; enable IP Remote on the TV")


class TizenIpControl:
    """Exact input selection with read-back, and power commands that do not toggle."""

    def __init__(
        self,
        host: str,
        token: str,
        *,
        port: int = PORTS[0],
        timeout: float = 4.0,
    ) -> None:
        self._host = host
        self._token = token
        self._port = port
        self._timeout = timeout
        self._id = 0
        # The TV serves one connection at a time and resets overlapping ones.
        self._lock = asyncio.Lock()

    async def request(self, method: str, **params: Any) -> dict[str, Any]:
        """Call one method. With only the token it reads; with a value it writes."""
        async with self._lock:
            self._id += 1
            payload = {
                "jsonrpc": "2.0",
                "id": self._id,
                "method": method,
                "params": {"AccessToken": self._token, **params},
            }
            body = await _post(self._host, self._port, payload, self._timeout)
        return parse_reply(body, with_token=True)

    async def input_source(self) -> str | None:
        """The input the TV is on (the one underneath while an app is on screen).

        Read from the state call: while the TV boots that one gives no answer, where reading the
        input method returns the old input.
        """
        value = (await self.request("getTVStates")).get("inputSource")
        return str(value) if value else None

    async def power(self, on: bool) -> None:
        """Turn the TV on or off. Unlike the power key this does not toggle."""
        await self.request("powerControl", power="powerOn" if on else "powerOff")

    async def select_input(
        self, source: str, *, hold: float = 3.0, timeout: float = 30.0, poll: float = 0.5
    ) -> None:
        """Select an input and return only once the TV has stayed on it for ``hold`` seconds.

        A TV that is still booting answers a write as if it worked and then goes back to its last
        input, so an accepted write proves nothing. This writes, reads back, and writes again for
        as long as the TV reports anything else. A failed read says nothing about the input, so it
        neither counts as held nor starts over.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        since: float | None = None
        write = True  # always once: it also leaves an app that covers the same input
        problem: TizenError | None = None
        while loop.time() < deadline:
            try:
                if write:
                    await self.request("inputSourceControl", inputSource=source)
                    write = False
                current = await self.input_source()
                problem = None
            except TizenError as err:
                problem = err
            else:
                if current != source:
                    since, write = None, True
                elif since is None:
                    since = loop.time()
                if since is not None and loop.time() - since >= hold:
                    return
            await asyncio.sleep(poll)
        if problem:
            raise problem
        raise TizenResponseError(f"the TV did not stay on {source}")
