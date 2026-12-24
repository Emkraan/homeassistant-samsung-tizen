"""Entry setup, states and the off-instead-of-unavailable behavior."""

from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.samsung_tizen.tizenapi import AppStatus, TizenConnectionError


async def _setup(hass: HomeAssistant, entry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_on_with_app(hass, entry, tv):
    await _setup(hass, entry)
    player = hass.states.get("media_player.living_room_tv")
    assert player.state == "on"
    assert player.attributes["source"] == "YouTube"
    assert hass.states.get("sensor.living_room_tv_active_app").state == "YouTube"
    assert hass.states.get("binary_sensor.living_room_tv_app_on_screen").state == "on"


async def test_off_is_off_not_unavailable(hass, entry, tv):
    tv["on"] = False
    await _setup(hass, entry)
    assert hass.states.get("media_player.living_room_tv").state == "off"
    assert hass.states.get("binary_sensor.living_room_tv_reachable").state == "off"
    assert hass.states.get("sensor.living_room_tv_active_app").state == "off"


async def test_input_means_no_app(hass, entry, tv):
    tv["app"] = "none"
    await _setup(hass, entry)
    assert hass.states.get("sensor.living_room_tv_active_app").state == "none"
    assert hass.states.get("binary_sensor.living_room_tv_app_on_screen").state == "off"
    assert hass.states.get("sensor.living_room_tv_input").state == "External input"
    assert hass.states.get("media_player.living_room_tv").attributes["source"] == "External input"


async def test_input_entity_names_the_hdmi_port(hass, entry, tv):
    tv["app"] = "none"
    hass.states.async_set("select.living_room_source", "HDMI2")
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, options={"input_entity": "select.living_room_source"}
    )
    await _setup(hass, entry)
    assert hass.states.get("sensor.living_room_tv_input").state == "HDMI2"
    hass.states.async_set("select.living_room_source", "HDMI1")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.living_room_tv_input").state == "HDMI1"


async def test_input_entity_can_be_a_media_player(hass, entry, tv):
    tv["app"] = "none"
    hass.states.async_set("media_player.living_room_smartthings", "on", {"source": "HDMI2"})
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, options={"input_entity": "media_player.living_room_smartthings"}
    )
    await _setup(hass, entry)
    assert hass.states.get("sensor.living_room_tv_input").state == "HDMI2"


async def test_input_is_off_when_tv_off(hass, entry, tv):
    tv["on"] = False
    await _setup(hass, entry)
    assert hass.states.get("sensor.living_room_tv_input").state == "off"


async def test_send_key_service(hass, entry, tv):
    await _setup(hass, entry)
    await hass.services.async_call(
        "samsung_tizen",
        "send_key",
        {"entity_id": "media_player.living_room_tv", "key": "home"},
        blocking=True,
    )
    tv["send_key"].assert_awaited()


async def _turn_on(hass):
    await hass.services.async_call(
        "media_player", "turn_on", {"entity_id": "media_player.living_room_tv"}, blocking=True
    )


async def test_turn_on_leaves_the_power_key_alone_while_the_tv_boots(hass, entry, tv):
    """A waking TV reports standby for a few seconds; the toggling power key must not be sent."""
    tv["on"] = False
    await _setup(hass, entry)

    async def wake(*_args, **_kwargs):
        # Up on the network, but reporting standby for the next three polls, as a booting TV does.
        tv["on"], tv["standby_polls"] = True, 3

    with (
        patch("custom_components.samsung_tizen.media_player.send_magic_packet", side_effect=wake),
        patch("custom_components.samsung_tizen.media_player._WAKE_POLL", 0.01),
        patch("custom_components.samsung_tizen.media_player._WAKE_WAIT", 2.0),
    ):
        await _turn_on(hass)
    await hass.async_block_till_done()
    assert hass.states.get("media_player.living_room_tv").state == "on"
    tv["send_key"].assert_not_awaited()


async def test_turn_on_presses_power_once_when_stuck_in_standby(hass, entry, tv):
    """A TV that stays awake but not on after the whole wait gets one power key press."""
    tv["standby"] = True
    await _setup(hass, entry)
    with (
        patch("custom_components.samsung_tizen.media_player.send_magic_packet", new=AsyncMock()),
        patch("custom_components.samsung_tizen.media_player._WAKE_POLL", 0.01),
        patch("custom_components.samsung_tizen.media_player._WAKE_WAIT", 0.1),
    ):
        await _turn_on(hass)
    tv["send_key"].assert_awaited_once_with("KEY_POWER")


APP = "111299001912"
PLAYER = "media_player.living_room_tv"


async def _app_command(hass, service, statuses):
    """Run an app service against a TV that answers ``statuses``, then keeps the last one."""
    answers = list(statuses)

    async def app_status(app_id):
        if app_id != APP:
            return None
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, Exception):
            raise answer
        running, visible = answer
        return AppStatus(APP, "YouTube", running, visible, "1")

    # The first refresh request starts the 10 second hold; the command must not wait for it.
    await hass.services.async_call(
        "homeassistant", "update_entity", {"entity_id": [PLAYER]}, blocking=True
    )
    with (
        patch(
            "custom_components.samsung_tizen.coordinator.TizenRest.app_status",
            side_effect=app_status,
        ),
        patch(
            f"custom_components.samsung_tizen.coordinator.TizenRest.{service}",
            new=AsyncMock(return_value=True),
        ),
        patch("custom_components.samsung_tizen.media_player._APP_POLL", 0.01),
        patch("custom_components.samsung_tizen.media_player._APP_WAIT", 0.5),
    ):
        await hass.services.async_call(
            "samsung_tizen", service, {"entity_id": PLAYER, "app_id": APP}, blocking=True
        )
    return hass.states.get(PLAYER)


async def test_close_app_returns_when_the_app_is_gone(hass, entry, tv):
    assert await async_setup_component(hass, "homeassistant", {})
    await _setup(hass, entry)
    slow = [(True, False), TizenConnectionError("busy"), (True, False), (False, False)]
    state = await _app_command(hass, "close_app", slow)
    assert state.attributes["running_apps"] == []


async def test_launch_app_returns_when_the_app_is_on_screen(hass, entry, tv):
    tv["app"] = "none"
    assert await async_setup_component(hass, "homeassistant", {})
    await _setup(hass, entry)
    state = await _app_command(hass, "launch_app", [(True, False), (True, False), (True, True)])
    assert state.attributes["app_id"] == APP


async def test_app_command_gives_up_and_reports_what_is_there(hass, entry, tv):
    assert await async_setup_component(hass, "homeassistant", {})
    await _setup(hass, entry)
    state = await _app_command(hass, "close_app", [(True, True)])
    assert state.attributes["app_id"] == APP
