"""REST client for the Tizen TV on port 8001 (no authentication needed)."""

from __future__ import annotations

import json
from typing import Any

import aiohttp

from .errors import TizenConnectionError, TizenResponseError
from .models import AppStatus, DeviceInfo

DEFAULT_PORT = 8001


def _power_state(device: dict) -> str:
    """A missing PowerState means a TV that never reports it (on); a blank one is a display that is awake but not on."""
    value = device.get("PowerState")
    if value is None:
        return "on"
    return str(value).strip() or "standby"


def _flag(value: Any) -> bool:
    return str(value).lower() == "true"


def parse_device_info(payload: dict[str, Any]) -> DeviceInfo:
    """Turn the ``/api/v2/`` JSON body into a DeviceInfo."""
    device = payload.get("device")
    if not isinstance(device, dict):
        raise TizenResponseError("no device block in /api/v2/ response")
    supports: dict[str, str] = {}
    raw_support = payload.get("isSupport")
    if isinstance(raw_support, str):
        try:
            parsed = json.loads(raw_support)
            if isinstance(parsed, dict):
                supports = {str(k): str(v) for k, v in parsed.items()}
        except ValueError:
            supports = {}
    udn = str(device.get("duid") or device.get("id") or payload.get("id") or "")
    if not udn:
        raise TizenResponseError("TV did not report a unique id")
    return DeviceInfo(
        udn=udn.removeprefix("uuid:"),
        name=str(device.get("name") or payload.get("name") or "Samsung TV"),
        model=str(device.get("modelName") or ""),
        model_code=str(device.get("model") or ""),
        os=str(device.get("OS") or ""),
        power_state=_power_state(device),
        resolution=str(device.get("resolution") or ""),
        network_type=str(device.get("networkType") or ""),
        mac=str(device.get("wifiMac") or "").lower(),
        api_version=str(payload.get("version") or ""),
        country=str(device.get("countryCode") or ""),
        language=str(device.get("Language") or ""),
        token_auth=_flag(device.get("TokenAuthSupport")),
        frame_tv=_flag(device.get("FrameTVSupport")),
        developer_mode=str(device.get("developerMode") or "0") not in ("0", ""),
        supports=supports,
        raw=payload,
    )


class TizenRest:
    """Read device facts and control apps over the plain HTTP API."""

    def __init__(
        self,
        host: str,
        *,
        port: int = DEFAULT_PORT,
        timeout: float = 5.0,
    ) -> None:
        self._base = f"http://{host}:{port}/api/v2"
        self._timeout = aiohttp.ClientTimeout(total=timeout)

    async def _request(self, method: str, path: str) -> tuple[int, str]:
        # The TV closes the connection after every answer without announcing it. A pooled one looks
        # usable for a moment, and a command sent right after another request then fails, although
        # the TV may have carried it out, so each request gets its own connection.
        connector = aiohttp.TCPConnector(force_close=True)
        try:
            async with (
                aiohttp.ClientSession(connector=connector) as session,
                session.request(method, f"{self._base}{path}", timeout=self._timeout) as resp,
            ):
                return resp.status, await resp.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise TizenConnectionError(f"{method} {path}: {err!r}") from err

    async def device_info(self) -> DeviceInfo:
        """Return identity, capability and power facts."""
        status, body = await self._request("GET", "/")
        if status != 200:
            raise TizenResponseError(f"/api/v2/ answered HTTP {status}")
        try:
            payload = json.loads(body)
        except ValueError as err:
            raise TizenResponseError("/api/v2/ did not return JSON") from err
        return parse_device_info(payload)

    async def app_status(self, app_id: str) -> AppStatus | None:
        """Return the app's state, or None when the app is not installed."""
        status, body = await self._request("GET", f"/applications/{app_id}")
        if status == 404:
            return None
        if status != 200:
            raise TizenResponseError(f"app {app_id} answered HTTP {status}")
        try:
            data = json.loads(body)
        except ValueError as err:
            raise TizenResponseError(f"app {app_id} did not return JSON") from err
        if "running" not in data:
            return None
        return AppStatus(
            app_id=str(data.get("id") or app_id),
            name=str(data.get("name") or app_id),
            running=bool(data.get("running")),
            visible=bool(data.get("visible")),
            version=str(data.get("version") or ""),
        )

    async def launch_app(self, app_id: str) -> bool:
        """Start an app, or bring a running one to the front."""
        status, _ = await self._request("POST", f"/applications/{app_id}")
        return status == 200

    async def close_app(self, app_id: str) -> bool:
        """Stop a running app."""
        status, body = await self._request("DELETE", f"/applications/{app_id}")
        return status == 200 and body.strip().lower().startswith("true")
