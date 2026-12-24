"""Media player for a Samsung Tizen TV."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable
from typing import Any

import voluptuous as vol
from homeassistant.components import media_source
from homeassistant.components.media_player import (
    BrowseMedia,
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
    async_process_play_media_url,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TizenConfigEntry
from .const import (
    CONF_BROADCAST,
    DEFAULT_BROADCAST,
    SERVICE_CLOSE_APP,
    SERVICE_LAUNCH_APP,
    SERVICE_SEND_KEY,
    SERVICE_SEND_TEXT,
)
from .entity import TizenEntity
from .tizenapi import INPUTS, AppStatus, TizenError, send_magic_packet

PARALLEL_UPDATES = 1

SOURCE_TV = "TV"
SOURCE_HDMI = "HDMI"
_DLNA_ACTIVE = {"PLAYING", "PAUSED_PLAYBACK", "TRANSITIONING"}
_DLNA_CLASS = {
    MediaType.MUSIC: ("object.item.audioItem", "audio/mpeg"),
    MediaType.VIDEO: ("object.item.videoItem", "video/mp4"),
    MediaType.IMAGE: ("object.item.imageItem", "image/jpeg"),
}
_WAKE_WAIT = 20.0  # seconds to wait for a woken TV to report on before the power key
_WAKE_POLL = 1.0  # seconds between checks while waiting
_APP_WAIT = 8.0  # seconds to wait for the TV to report an app on screen, or gone
_APP_POLL = 0.3  # seconds between checks while waiting
_OFF_WAIT = 4.0  # seconds a TV takes to report standby after an IP Control power off


async def async_setup_entry(
    hass: HomeAssistant, entry: TizenConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the media player and its entity services."""
    async_add_entities([TizenMediaPlayer(entry.runtime_data)])
    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        SERVICE_LAUNCH_APP, {vol.Required("app_id"): cv.string}, "async_launch_app"
    )
    platform.async_register_entity_service(
        SERVICE_CLOSE_APP, {vol.Optional("app_id"): cv.string}, "async_close_app"
    )
    platform.async_register_entity_service(
        SERVICE_SEND_KEY,
        {
            vol.Required("key"): cv.string,
            vol.Optional("hold", default=0.0): vol.All(vol.Coerce(float), vol.Range(min=0, max=10)),
        },
        "async_send_key",
    )
    platform.async_register_entity_service(
        SERVICE_SEND_TEXT, {vol.Required("text"): cv.string}, "async_send_text"
    )


class TizenMediaPlayer(TizenEntity, MediaPlayerEntity):
    """The TV as a media player."""

    _attr_name = None
    _attr_device_class = MediaPlayerDeviceClass.TV
    _attr_supported_features = (
        MediaPlayerEntityFeature.TURN_ON
        | MediaPlayerEntityFeature.TURN_OFF
        | MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.VOLUME_MUTE
        | MediaPlayerEntityFeature.SELECT_SOURCE
        | MediaPlayerEntityFeature.PLAY_MEDIA
        | MediaPlayerEntityFeature.BROWSE_MEDIA
        | MediaPlayerEntityFeature.PLAY
        | MediaPlayerEntityFeature.PAUSE
        | MediaPlayerEntityFeature.STOP
        | MediaPlayerEntityFeature.SEEK
    )

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "media_player")

    # state

    @property
    def _dlna_active(self) -> bool:
        data = self.coordinator.data
        return bool(data and data.transport and data.transport.state in _DLNA_ACTIVE)

    @property
    def state(self) -> MediaPlayerState:
        """On, off, or playing/paused while a DLNA cast is active."""
        data = self.coordinator.data
        if not data or not data.is_on:
            return MediaPlayerState.OFF
        if data.transport:
            if data.transport.state == "PLAYING":
                return MediaPlayerState.PLAYING
            if data.transport.state == "PAUSED_PLAYBACK":
                return MediaPlayerState.PAUSED
        return MediaPlayerState.ON

    @property
    def volume_level(self) -> float | None:
        """Volume 0..1."""
        data = self.coordinator.data
        return data.audio.volume / 100 if data and data.is_on and data.audio else None

    @property
    def is_volume_muted(self) -> bool | None:
        """Mute state."""
        data = self.coordinator.data
        return data.audio.muted if data and data.is_on and data.audio else None

    @property
    def source(self) -> str | None:
        """App on screen, else the selected input, else ``External input``."""
        return self.coordinator.current_input()

    @property
    def source_list(self) -> list[str]:
        """Installed apps, then the inputs (only the TV and HDMI keys without IP Control)."""
        inputs = list(INPUTS) if self.coordinator.ip_control else [SOURCE_TV, SOURCE_HDMI]
        return sorted(self.coordinator.app_names.values()) + inputs

    @property
    def app_id(self) -> str | None:
        """Id of the app on screen."""
        data = self.coordinator.data
        app = data.visible_app if data and data.is_on else None
        return app.app_id if app else None

    @property
    def app_name(self) -> str | None:
        """Name of the app on screen."""
        data = self.coordinator.data
        app = data.visible_app if data and data.is_on else None
        return app.name if app else None

    @property
    def media_content_id(self) -> str | None:
        """URL of the active DLNA cast."""
        data = self.coordinator.data
        return data.transport.uri or None if self._dlna_active and data.transport else None

    @property
    def media_position(self) -> int | None:
        """Seconds into the active DLNA item."""
        data = self.coordinator.data
        if not (self._dlna_active and data.transport):
            return None
        return _seconds(data.transport.position)

    @property
    def media_duration(self) -> int | None:
        """Length of the active DLNA item in seconds."""
        data = self.coordinator.data
        if not (self._dlna_active and data.transport):
            return None
        return _seconds(data.transport.duration)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Running apps and the raw power state, for automations."""
        data = self.coordinator.data
        return {
            "running_apps": [a.name for a in data.running_apps] if data and data.is_on else [],
            "power_state": data.power_state if data else "off",
        }

    # commands

    async def _guard(self, coro) -> None:
        try:
            await coro
        except TizenError as err:
            raise HomeAssistantError(f"Samsung TV: {err}") from err

    async def _settle_refresh(self, delay: float = 0.6) -> None:
        await asyncio.sleep(delay)
        await self.coordinator.async_request_refresh()

    async def _confirm_app(self, app_id: str, done: Callable[[AppStatus], bool]) -> None:
        """Ask the TV about one app until it is ``done``, then refresh.

        ``async_request_refresh`` is held back for up to 10 seconds after another refresh, so an
        automation would act on the old state. This asks about the app itself and refreshes at once.
        An app the TV does not report on is not waited for.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _APP_WAIT
        while loop.time() < deadline:
            with contextlib.suppress(TizenError):
                status = await self.coordinator.rest.app_status(app_id)
                if status is None or done(status):
                    break
            await asyncio.sleep(_APP_POLL)
        await self.coordinator.async_refresh()

    async def async_turn_on(self) -> None:
        """Wake the TV and wait for it to report on.

        Wake-on-LAN reaches a TV that has left the network. One that is in standby ignores it, so
        IP Control, when paired, tells it to turn on; that command does not toggle.

        The power key toggles, and a TV that is waking reports standby for several seconds, so
        the key is only a last resort without IP Control: it is pressed once, and only if the TV is still awake on
        the network but not on after the whole wake wait. Pressing it earlier switched a TV that
        was already waking straight back off.
        """
        info = self.coordinator.device_info
        mac = info.mac if info else self.coordinator.config_entry.data.get("mac")
        broadcast = self.coordinator.config_entry.options.get(CONF_BROADCAST, DEFAULT_BROADCAST)
        if mac:
            await send_magic_packet(mac, broadcast=broadcast)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _WAKE_WAIT
        ip_control = self.coordinator.ip_control
        while loop.time() < deadline:
            data = self.coordinator.data
            if ip_control and data and data.reachable:
                with contextlib.suppress(TizenError):
                    await ip_control.power(True)
            await asyncio.sleep(_WAKE_POLL)
            await self.coordinator.async_refresh()
            data = self.coordinator.data
            if data and data.is_on:
                return
        data = self.coordinator.data
        if not ip_control and data and data.reachable and not data.is_on:
            with contextlib.suppress(TizenError):
                await self.coordinator.remote.send_key("KEY_POWER")

    async def async_turn_off(self) -> None:
        """Turn off through IP Control, else press the power key only if the TV is on (it toggles)."""
        if self.coordinator.ip_control:
            try:
                await self.coordinator.ip_control.power(False)
            except TizenError:
                await self.coordinator.async_refresh()
            else:
                await self._settle_refresh(_OFF_WAIT)
                return
        data = self.coordinator.data
        if data and data.is_on:
            await self._guard(self.coordinator.remote.send_key("KEY_POWER"))
            await self._settle_refresh(2.0)

    async def async_set_volume_level(self, volume: float) -> None:
        """Set the volume."""
        await self._guard(self.coordinator.upnp.set_volume(round(volume * 100)))
        await self._settle_refresh()

    async def async_volume_up(self) -> None:
        """Volume up one step, with the on-screen indicator."""
        await self._guard(self.coordinator.remote.send_key("KEY_VOLUP"))
        await self._settle_refresh()

    async def async_volume_down(self) -> None:
        """Volume down one step, with the on-screen indicator."""
        await self._guard(self.coordinator.remote.send_key("KEY_VOLDOWN"))
        await self._settle_refresh()

    async def async_mute_volume(self, mute: bool) -> None:
        """Mute or unmute."""
        await self._guard(self.coordinator.upnp.set_mute(mute))
        await self._settle_refresh()

    async def async_select_source(self, source: str) -> None:
        """Launch an app by name, or switch to an input.

        With IP Control the call returns once the TV has stayed on the input, and fails if it did
        not. Without it the TV and HDMI keys are pressed, and HDMI only moves to the next input.
        """
        if self.coordinator.ip_control and source in INPUTS:
            await self._guard(self.coordinator.ip_control.select_input(source))
            await self.coordinator.async_refresh()
            return
        if source == SOURCE_TV:
            await self._guard(self.coordinator.remote.send_key("KEY_TV"))
        elif source == SOURCE_HDMI:
            await self._guard(self.coordinator.remote.send_key("KEY_HDMI"))
        else:
            app_id = next((i for i, n in self.coordinator.app_names.items() if n == source), None)
            if app_id is None:
                raise HomeAssistantError(f"Unknown source {source!r}")
            await self.async_launch_app(app_id)
            return
        await self._settle_refresh()

    async def async_launch_app(self, app_id: str) -> None:
        """Launch an app by id (or bring it to the front); returns once it is on screen."""
        ok = await self._guard_bool(self.coordinator.rest.launch_app(app_id))
        if not ok:
            raise HomeAssistantError(f"The TV would not launch app {app_id}")
        await self._confirm_app(app_id, lambda app: app.visible)

    async def async_close_app(self, app_id: str | None = None) -> None:
        """Close an app by id, or the one on screen when no id is given; returns once it is gone."""
        target = app_id or self.app_id
        if not target:
            raise HomeAssistantError("No app on screen to close")
        await self._guard(self.coordinator.rest.close_app(target))
        await self._confirm_app(target, lambda app: not app.running)

    async def _guard_bool(self, coro) -> bool:
        try:
            return await coro
        except TizenError as err:
            raise HomeAssistantError(f"Samsung TV: {err}") from err

    async def async_send_key(self, key: str, hold: float = 0.0) -> None:
        """Send a remote key."""
        await self._guard(self.coordinator.remote.send_key(key, hold=hold))

    async def async_send_text(self, text: str) -> None:
        """Type into an open on-screen keyboard."""
        await self._guard(self.coordinator.remote.send_text(text))

    async def async_media_play(self) -> None:
        """Play or resume."""
        await self._transport("play", "KEY_PLAY")

    async def async_media_pause(self) -> None:
        """Pause."""
        await self._transport("pause", "KEY_PAUSE")

    async def async_media_stop(self) -> None:
        """Stop."""
        await self._transport("stop", "KEY_STOP")

    async def _transport(self, method: str, key: str) -> None:
        if self._dlna_active:
            await self._guard(getattr(self.coordinator.upnp, method)())
        else:
            await self._guard(self.coordinator.remote.send_key(key))
        await self._settle_refresh()

    async def async_media_seek(self, position: float) -> None:
        """Seek inside a DLNA cast."""
        secs = int(position)
        await self._guard(
            self.coordinator.upnp.seek(f"{secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}")
        )
        await self._settle_refresh()

    async def async_play_media(
        self, media_type: MediaType | str, media_id: str, **kwargs: Any
    ) -> None:
        """Launch an app (type ``app``) or cast a media URL over DLNA."""
        if media_type == MediaType.APP:
            await self.async_launch_app(media_id)
            return
        if media_source.is_media_source_id(media_id):
            resolved = await media_source.async_resolve_media(self.hass, media_id, self.entity_id)
            media_id = async_process_play_media_url(self.hass, resolved.url)
            media_type = resolved.mime_type.split("/")[0] or media_type
        else:
            media_id = async_process_play_media_url(self.hass, media_id)
        kind = str(media_type).split("/")[0]
        upnp_class, mime = _DLNA_CLASS.get(kind, _DLNA_CLASS[MediaType.VIDEO])
        title = (kwargs.get("extra") or {}).get("title", "Home Assistant")
        await self._guard(
            self.coordinator.upnp.play_uri(media_id, title=title, upnp_class=upnp_class, mime=mime)
        )
        await self._settle_refresh(1.0)

    async def async_browse_media(
        self, media_content_type: MediaType | str | None = None, media_content_id: str | None = None
    ) -> BrowseMedia:
        """Browse Home Assistant media sources to cast."""
        return await media_source.async_browse_media(
            self.hass,
            media_content_id,
            content_filter=lambda item: item.media_content_type.startswith(
                ("audio/", "video/", "image/")
            ),
        )


def _seconds(value: str) -> int | None:
    parts = value.split(":")
    try:
        nums = [int(float(p)) for p in parts]
    except ValueError:
        return None
    total = 0
    for n in nums:
        total = total * 60 + n
    return total
