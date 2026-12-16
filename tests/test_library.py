"""Pure library tests: parsing, SOAP, keys, wake packet, catalog."""

import json

import pytest

from custom_components.samsung_tizen.tizenapi import (
    load_catalog,
    normalise_key,
    parse_device_info,
    parse_extra_apps,
)
from custom_components.samsung_tizen.tizenapi.errors import TizenResponseError
from custom_components.samsung_tizen.tizenapi.upnp import build_envelope, parse_response
from custom_components.samsung_tizen.tizenapi.wol import magic_packet, normalise_mac

PAYLOAD = {
    "version": "2.0.25",
    "device": {
        "duid": "uuid:00000000-0000-4000-8000-000000000001",
        "name": "Living Room TV",
        "modelName": "UN55TU7000FXZA",
        "PowerState": "on",
        "TokenAuthSupport": "true",
        "FrameTVSupport": "false",
        "wifiMac": "AA:BB:CC:DD:EE:01",
    },
    "isSupport": json.dumps({"remote_available": "true"}),
}


def test_parse_device_info():
    info = parse_device_info(PAYLOAD)
    assert info.udn == "00000000-0000-4000-8000-000000000001"
    assert info.is_on and info.token_auth and not info.frame_tv
    assert info.mac == "aa:bb:cc:dd:ee:01"
    assert info.supports["remote_available"] == "true"


def test_parse_device_info_rejects_garbage():
    with pytest.raises(TizenResponseError):
        parse_device_info({"x": 1})


def test_standby_is_not_on():
    p = json.loads(json.dumps(PAYLOAD))
    p["device"]["PowerState"] = "standby"
    assert not parse_device_info(p).is_on


def test_blank_power_state_is_not_on():
    p = json.loads(json.dumps(PAYLOAD))
    p["device"]["PowerState"] = ""
    assert not parse_device_info(p).is_on


def test_missing_power_state_is_on():
    p = json.loads(json.dumps(PAYLOAD))
    del p["device"]["PowerState"]
    assert parse_device_info(p).is_on


def test_soap_roundtrip():
    body = build_envelope("RenderingControl", "SetVolume", [("DesiredVolume", 5)])
    assert "<DesiredVolume>5</DesiredVolume>" in body
    xml = (
        '<s:Envelope xmlns:s="x"><s:Body><u:GetVolumeResponse xmlns:u="y">'
        "<CurrentVolume>24</CurrentVolume></u:GetVolumeResponse></s:Body></s:Envelope>"
    )
    assert parse_response(xml) == {"CurrentVolume": "24"}


def test_keys():
    assert normalise_key("home") == "KEY_HOME"
    assert normalise_key("volup") == "KEY_VOLUP"
    assert normalise_key("KEY_MUTE") == "KEY_MUTE"


def test_wol():
    assert normalise_mac("AA-BB-CC-DD-EE-01") == "aa:bb:cc:dd:ee:01"
    pkt = magic_packet("aa:bb:cc:dd:ee:01")
    assert len(pkt) == 102 and pkt[:6] == b"\xff" * 6
    with pytest.raises(ValueError):
        normalise_mac("nope")


def test_catalog_and_extra_apps():
    assert load_catalog()["111299001912"] == "YouTube"
    assert parse_extra_apps("123=Foo\n# c\n456") == {"123": "Foo", "456": "456"}
