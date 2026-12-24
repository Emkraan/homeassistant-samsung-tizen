"""IP Control: parsing, the confirm loop, pairing, and how the entities use it."""

import asyncio
import datetime
import json
import ssl
from unittest.mock import AsyncMock, patch

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir

from custom_components.samsung_tizen.const import DOMAIN
from custom_components.samsung_tizen.tizenapi import (
    TizenAuthError,
    TizenConnectionError,
    TizenIpControl,
    TizenPairingTimeout,
    TizenResponseError,
)
from custom_components.samsung_tizen.tizenapi.ipcontrol import parse_reply

IPC = "custom_components.samsung_tizen.TizenIpControl"
POST = "custom_components.samsung_tizen.tizenapi.ipcontrol._post"
PLAYER = "media_player.living_room_tv"


class FakeTv:
    """Answers like the TV: a write is always echoed, whether or not it is applied."""

    def __init__(self, source="HDMI1", *, dropped_writes=0, silent_reads=0):
        self.source = source
        self.dropped = dropped_writes
        self.silent = silent_reads
        self.writes = []
        self.power = []

    async def post(self, _host, _port, payload, _timeout):
        params = payload["params"]
        method = payload["method"]
        result = {}
        if method == "powerControl":
            self.power.append(params["power"])
            result = {"power": params["power"]}
        elif method == "inputSourceControl":
            self.writes.append(params["inputSource"])
            if self.dropped:
                self.dropped -= 1
            else:
                self.source = params["inputSource"]
            result = {"inputSource": params["inputSource"]}
        elif self.silent:
            self.silent -= 1
            raise TizenConnectionError("booting")
        else:
            result = {"inputSource": self.source}
        return json.dumps({"jsonrpc": "2.0", "id": "1", "result": result})


async def _select(tv, source="HDMI2", **kwargs):
    with patch(POST, side_effect=tv.post):
        await TizenIpControl("h", "t").select_input(
            source, **{"hold": 0.03, "poll": 0.01, "timeout": 1.0, **kwargs}
        )


async def test_select_input():
    tv = FakeTv()
    await _select(tv)
    assert tv.source == "HDMI2" and tv.writes == ["HDMI2"]


async def test_select_input_writes_again_when_a_booting_tv_drops_the_write():
    tv = FakeTv(dropped_writes=2, silent_reads=1)
    await _select(tv)
    assert tv.source == "HDMI2" and len(tv.writes) >= 3


async def test_select_input_always_writes_once():
    """An app hides the input the TV already reports, so matching is not enough to skip."""
    tv = FakeTv("HDMI2")
    await _select(tv)
    assert tv.writes == ["HDMI2"]


async def test_select_input_catches_a_late_revert():
    tv = FakeTv()
    reads = 0
    plain = tv.post

    async def post(host, port, payload, timeout):
        nonlocal reads
        if payload["method"] == "getTVStates":
            reads += 1
            if reads == 2:
                tv.source = "HDMI1"
        return await plain(host, port, payload, timeout)

    tv.post = post
    await _select(tv)
    assert tv.source == "HDMI2" and tv.writes == ["HDMI2", "HDMI2"]


async def test_select_input_ignores_a_failed_read():
    """A read that gets no answer must not make it write again or start the hold over."""
    tv = FakeTv(silent_reads=3)
    await _select(tv)
    assert tv.writes == ["HDMI2"]


def _server_context(path):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "tv")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    pem = path / "tv.pem"
    pem.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        + cert.public_bytes(serialization.Encoding.PEM)
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(pem)
    return context


async def test_back_to_back_requests_when_the_tv_hangs_up_after_each_answer(
    tmp_path, socket_enabled
):
    """The TV serves one request per connection and does not announce that it closes it."""
    handlers = []

    async def serve(reader, writer):
        handlers.append(asyncio.current_task())
        head = await reader.readuntil(b"\r\n\r\n")
        size = next(
            int(line.split(b":")[1])
            for line in head.split(b"\r\n")
            if line.lower().startswith(b"content-length")
        )
        await reader.readexactly(size)
        body = b'{"jsonrpc": "2.0", "id": "1", "result": {"inputSource": "HDMI2"}}'
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
        await writer.drain()
        await asyncio.sleep(0.02)  # it hangs up a moment later, so a pooled connection looks open
        writer.close()

    context = await asyncio.to_thread(_server_context, tmp_path)
    server = await asyncio.start_server(serve, "127.0.0.1", 0, ssl=context)
    try:
        tv = TizenIpControl("127.0.0.1", "t", port=server.sockets[0].getsockname()[1])
        for _ in range(6):
            assert await tv.input_source() == "HDMI2"
        assert len(handlers) == 6
        await tv.select_input("HDMI2", hold=0.05, poll=0.01, timeout=2.0)
    finally:
        server.close()
        await asyncio.gather(*handlers)


async def test_select_input_fails_when_the_tv_never_obeys():
    with pytest.raises(TizenResponseError):
        await _select(FakeTv(dropped_writes=10_000), timeout=0.1)


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ('{"code": -32700, "message": "Parse error"}', TizenAuthError),
        ('{"id": "1", "error": {"code": -32010, "message": "Unauthorized"}}', TizenAuthError),
        (
            '{"id": "1", "error": {"code": -32601, "message": "Method not found"}}',
            TizenResponseError,
        ),
        ("nonsense", TizenResponseError),
        ('{"result": 1}', TizenResponseError),
    ],
)
def test_parse_reply_errors(body, error):
    with pytest.raises(error):
        parse_reply(body, with_token=True)


async def _setup(hass, entry):
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_input_and_sources(hass, ip_entry, tv):
    tv["app"] = "none"
    with patch(f"{IPC}.input_source", new=AsyncMock(return_value="HDMI2")):
        await _setup(hass, ip_entry)
    player = hass.states.get(PLAYER)
    assert player.attributes["source"] == "HDMI2"
    assert hass.states.get("sensor.living_room_tv_input").state == "HDMI2"
    assert player.attributes["source_list"][-5:] == ["TV", "HDMI1", "HDMI2", "HDMI3", "HDMI4"]


async def test_app_wins_over_the_input_underneath(hass, ip_entry, tv):
    with patch(f"{IPC}.input_source", new=AsyncMock(return_value="HDMI2")):
        await _setup(hass, ip_entry)
    assert hass.states.get(PLAYER).attributes["source"] == "YouTube"


async def _call(hass, service, **data):
    await hass.services.async_call(
        "media_player", service, {"entity_id": PLAYER, **data}, blocking=True
    )


async def test_select_source_uses_ip_control(hass, ip_entry, tv):
    tv["app"] = "none"
    with (
        patch(f"{IPC}.input_source", new=AsyncMock(return_value="HDMI2")),
        patch(f"{IPC}.select_input", new=AsyncMock()) as select,
    ):
        await _setup(hass, ip_entry)
        await _call(hass, "select_source", source="HDMI2")
    select.assert_awaited_once_with("HDMI2")
    tv["send_key"].assert_not_awaited()


async def test_select_source_reports_failure(hass, ip_entry, tv):
    with (
        patch(f"{IPC}.input_source", new=AsyncMock(return_value="HDMI1")),
        patch(f"{IPC}.select_input", new=AsyncMock(side_effect=TizenResponseError("no"))),
    ):
        await _setup(hass, ip_entry)
        with pytest.raises(HomeAssistantError):
            await _call(hass, "select_source", source="HDMI2")


async def test_turn_on_from_standby_uses_ip_control(hass, ip_entry, tv):
    tv["standby"] = True

    async def power(on):
        tv["standby"] = not on

    with (
        patch(f"{IPC}.input_source", new=AsyncMock(return_value="HDMI2")),
        patch(f"{IPC}.power", side_effect=power),
        patch("custom_components.samsung_tizen.media_player.send_magic_packet", new=AsyncMock()),
        patch("custom_components.samsung_tizen.media_player._WAKE_POLL", 0.01),
    ):
        await _setup(hass, ip_entry)
        await _call(hass, "turn_on")
    assert hass.states.get(PLAYER).state == "on"
    tv["send_key"].assert_not_awaited()


async def test_turn_off_never_follows_ip_control_with_the_toggling_key(hass, ip_entry, tv):
    """The TV still reports on for a moment after an accepted power off."""
    with (
        patch(f"{IPC}.input_source", new=AsyncMock(return_value="HDMI2")),
        patch(f"{IPC}.power", new=AsyncMock()) as power,
        patch("custom_components.samsung_tizen.media_player._OFF_WAIT", 0),
    ):
        await _setup(hass, ip_entry)
        await _call(hass, "turn_off")
    power.assert_awaited_once_with(False)
    tv["send_key"].assert_not_awaited()


async def test_turn_off_falls_back_to_the_key(hass, ip_entry, tv):
    with (
        patch(f"{IPC}.input_source", new=AsyncMock(return_value="HDMI2")),
        patch(f"{IPC}.power", new=AsyncMock(side_effect=TizenConnectionError("x"))),
    ):
        await _setup(hass, ip_entry)
        await _call(hass, "turn_off")
    tv["send_key"].assert_awaited_once_with("KEY_POWER")


async def test_dropped_pairing_raises_a_repair_that_clears(hass, ip_entry, tv):
    issue_id = f"ip_control_rejected_{ip_entry.entry_id}"
    issues = ir.async_get(hass)
    with patch(f"{IPC}.input_source", new=AsyncMock(side_effect=TizenAuthError("x"))) as read:
        await _setup(hass, ip_entry)
        coordinator = ip_entry.runtime_data
        assert issues.async_get_issue(DOMAIN, issue_id) is None
        await coordinator.async_refresh()
        await coordinator.async_refresh()
        assert issues.async_get_issue(DOMAIN, issue_id) is not None
        read.side_effect = None
        read.return_value = "HDMI2"
        await coordinator.async_refresh()
        assert issues.async_get_issue(DOMAIN, issue_id) is None


async def _open_pairing(hass, entry):
    entry.add_to_hass(hass)
    flow = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
    )
    assert flow["type"] == FlowResultType.MENU
    return await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"next_step_id": "ip_control"}
    )


async def test_pairing_flow(hass, entry):
    pair = "custom_components.samsung_tizen.config_flow.pair_ip_control"
    with patch("custom_components.samsung_tizen.async_setup_entry", return_value=True):
        flow = await _open_pairing(hass, entry)
        with patch(pair, new=AsyncMock(side_effect=TizenPairingTimeout("x"))):
            flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
        assert flow["errors"] == {"base": "pairing_timeout"}
        with patch(pair, new=AsyncMock(return_value=("abc", 1516))):
            flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
        await hass.async_block_till_done()
    assert flow["reason"] == "ip_control_paired"
    assert entry.data["ip_control_token"] == "abc" and entry.data["ip_control_port"] == 1516
    assert entry.data["token"] == "123"
