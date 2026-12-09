"""Entry setup, states and the off-instead-of-unavailable behavior."""

from homeassistant.core import HomeAssistant


async def _setup(hass: HomeAssistant, entry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_on_with_app(hass, entry, tv):
    await _setup(hass, entry)
    player = hass.states.get("media_player.tv_richard_office")
    assert player.state == "on"
    assert player.attributes["source"] == "YouTube"
    assert hass.states.get("sensor.tv_richard_office_active_app").state == "YouTube"
    assert hass.states.get("binary_sensor.tv_richard_office_app_on_screen").state == "on"


async def test_off_is_off_not_unavailable(hass, entry, tv):
    tv["on"] = False
    await _setup(hass, entry)
    assert hass.states.get("media_player.tv_richard_office").state == "off"
    assert hass.states.get("binary_sensor.tv_richard_office_reachable").state == "off"
    assert hass.states.get("sensor.tv_richard_office_active_app").state == "off"


async def test_input_means_no_app(hass, entry, tv):
    tv["app"] = "none"
    await _setup(hass, entry)
    assert hass.states.get("sensor.tv_richard_office_active_app").state == "none"
    assert hass.states.get("binary_sensor.tv_richard_office_app_on_screen").state == "off"


async def test_send_key_service(hass, entry, tv):
    await _setup(hass, entry)
    await hass.services.async_call(
        "samsung_tizen",
        "send_key",
        {"entity_id": "media_player.tv_richard_office", "key": "home"},
        blocking=True,
    )
    tv["send_key"].assert_awaited()
