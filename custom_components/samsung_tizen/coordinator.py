"""Polling coordinator: always loads, reports off (not unavailable) when the TV is dark."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    APP_CONCURRENCY,
    CONF_EXTRA_APPS,
    CONF_INPUT_ENTITY,
    DOMAIN,
    INPUT_EXTERNAL,
    IP_REJECT_LIMIT,
    ISSUE_IP_CONTROL,
    NOT_INSTALLED_RECHECK,
    PROBE_INTERVAL,
    PROBE_TIMEOUT,
    SCAN_INTERVAL,
)
from .tizenapi import (
    AppStatus,
    AudioState,
    DeviceInfo,
    TizenAuthError,
    TizenConnectionError,
    TizenError,
    TizenIpControl,
    TizenRemote,
    TizenRest,
    TizenUpnp,
    TransportInfo,
    load_catalog,
    parse_extra_apps,
)

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class TizenData:
    """One snapshot of the TV."""

    reachable: bool = False
    power_state: str = "off"
    info: DeviceInfo | None = None
    audio: AudioState | None = None
    transport: TransportInfo | None = None
    aspect_ratio: str | None = None
    input_source: str | None = None
    apps: dict[str, AppStatus] = field(default_factory=dict)

    @property
    def is_on(self) -> bool:
        """True when the TV is awake and answering."""
        return self.reachable and self.power_state.lower() == "on"

    @property
    def visible_app(self) -> AppStatus | None:
        """The app currently on screen, if any."""
        return next((a for a in self.apps.values() if a.visible), None)

    @property
    def running_apps(self) -> list[AppStatus]:
        """Every app the TV reports as running."""
        return [a for a in self.apps.values() if a.running]


class TizenCoordinator(DataUpdateCoordinator[TizenData]):
    """Owns the clients and keeps one snapshot fresh."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        rest: TizenRest,
        upnp: TizenUpnp,
        remote: TizenRemote,
        host: str,
        ip_control: TizenIpControl | None = None,
    ) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=SCAN_INTERVAL
        )
        self.rest = rest
        self.upnp = upnp
        self.remote = remote
        self.host = host
        self.ip_control = ip_control
        self._ip_rejects = 0
        self.device_info: DeviceInfo | None = None
        self.catalog: dict[str, str] = {}
        self._not_installed: dict[str, float] = {}
        self._probe_up: bool | None = None
        self._unsub_probe: callable | None = None
        self.reload_catalog()

    def reload_catalog(self) -> None:
        """Rebuild the tracked app ids from the shipped catalog plus the options."""
        catalog = load_catalog()
        catalog.update(parse_extra_apps(self.config_entry.options.get(CONF_EXTRA_APPS, "")))
        self.catalog = catalog
        self._not_installed = {k: v for k, v in self._not_installed.items() if k in catalog}

    def current_input(self) -> str | None:
        """What is on screen: an app name, the selected input, or a generic label.

        The input comes from IP Control when it is paired (``TV`` or ``HDMI1`` to ``HDMI4``).
        Without it the TV does not say which input is selected, so the optional ``input_entity``
        option (a source select or sensor, or a media player whose source is read) is read.
        """
        data = self.data
        if not data or not data.is_on:
            return None
        if data.visible_app:
            return data.visible_app.name
        if data.input_source:
            return data.input_source
        entity_id = self.config_entry.options.get(CONF_INPUT_ENTITY)
        if entity_id:
            state = self.hass.states.get(entity_id)
            if state and state.state not in ("unknown", "unavailable", ""):
                if entity_id.startswith("media_player."):
                    # A media player (for example the SmartThings TV) reports its input as
                    # the ``source`` attribute; its state is only on, off or idle.
                    source = state.attributes.get("source")
                    return str(source) if source else INPUT_EXTERNAL
                return state.state
        return INPUT_EXTERNAL

    async def async_start(self) -> None:
        """Start the fast reachability probe."""
        self._unsub_probe = async_track_time_interval(self.hass, self._probe, PROBE_INTERVAL)
        self.config_entry.async_on_unload(self.async_stop)

    @callback
    def async_stop(self) -> None:
        """Stop the probe."""
        if self._unsub_probe:
            self._unsub_probe()
            self._unsub_probe = None

    async def _probe(self, _now: object = None) -> None:
        """TCP probe: refresh immediately when the TV appears or disappears."""
        up = await self._tcp_up()
        if self._probe_up is not None and up != self._probe_up:
            self._probe_up = up
            await self.async_request_refresh()
        self._probe_up = up

    async def _tcp_up(self) -> bool:
        try:
            _, writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, 8001), timeout=PROBE_TIMEOUT
            )
        except (OSError, TimeoutError):
            return False
        writer.close()
        return True

    async def _async_update_data(self) -> TizenData:
        try:
            info = await self.rest.device_info()
        except TizenConnectionError:
            return TizenData(reachable=False, info=self.device_info)
        except TizenError as err:
            _LOGGER.debug("TV answered but not usefully: %s", err)
            return TizenData(reachable=False, info=self.device_info)
        self.device_info = info
        data = TizenData(reachable=True, power_state=info.power_state, info=info)
        if not info.is_on:
            return data

        previous = self.data
        results = await asyncio.gather(
            self.upnp.audio(),
            self.upnp.aspect_ratio(),
            self.upnp.transport(),
            self._poll_apps(),
            self._poll_input(),
            return_exceptions=True,
        )
        audio, aspect, transport, apps, source = results
        data.audio = audio if isinstance(audio, AudioState) else getattr(previous, "audio", None)
        data.aspect_ratio = (
            aspect if isinstance(aspect, str) else getattr(previous, "aspect_ratio", None)
        )
        data.transport = (
            transport
            if isinstance(transport, TransportInfo)
            else getattr(previous, "transport", None)
        )
        # A failed read keeps the last input only while the TV stayed on: after a wake it may differ.
        data.input_source = (
            source if isinstance(source, str) else getattr(previous, "input_source", None)
        )
        data.apps = apps if isinstance(apps, dict) else getattr(previous, "apps", {})
        for name, value in zip(
            ("audio", "aspect", "transport", "apps", "input"), results, strict=True
        ):
            if isinstance(value, Exception):
                _LOGGER.debug("%s poll failed: %r", name, value)
        return data

    async def _poll_input(self) -> str | None:
        """Read the selected input, and raise a repair when the TV has dropped the pairing."""
        if not self.ip_control:
            return None
        issue_id = f"{ISSUE_IP_CONTROL}_{self.config_entry.entry_id}"
        try:
            source = await self.ip_control.input_source()
        except TizenAuthError:
            self._ip_rejects += 1
            if self._ip_rejects == IP_REJECT_LIMIT:
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    issue_id,
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=ISSUE_IP_CONTROL,
                    translation_placeholders={"name": self.config_entry.title},
                )
            raise
        self._ip_rejects = 0
        ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        return source

    async def _poll_apps(self) -> dict[str, AppStatus]:
        now = time.monotonic()
        recheck = NOT_INSTALLED_RECHECK.total_seconds()
        ids = [
            app_id
            for app_id in self.catalog
            if app_id not in self._not_installed or now - self._not_installed[app_id] > recheck
        ]
        gate = asyncio.Semaphore(APP_CONCURRENCY)

        async def one(app_id: str) -> tuple[str, AppStatus | None, bool]:
            async with gate:
                try:
                    return app_id, await self.rest.app_status(app_id), True
                except TizenError:
                    return app_id, None, False

        found: dict[str, AppStatus] = {}
        for app_id, status, ok in await asyncio.gather(*(one(i) for i in ids)):
            if status is not None:
                found[app_id] = status
                self._not_installed.pop(app_id, None)
            elif ok:
                self._not_installed[app_id] = now
        return found

    @property
    def app_names(self) -> dict[str, str]:
        """Names for every installed tracked app, keyed by id."""
        if not self.data:
            return {}
        return {app_id: app.name for app_id, app in self.data.apps.items()}
