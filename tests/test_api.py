"""The network client, against canned replies."""

from __future__ import annotations

from pathlib import Path

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.sony_bluray.api import (
    BlurayError,
    PairingRequired,
    SonyBlurayClient,
    fingerprint,
    magic_packet,
    normalize_mac,
    parse_command_list,
)
from custom_components.sony_bluray.const import PowerState

HOST = "192.0.2.10"
MAC = "04:5d:4b:cb:c7:7c"
COMMANDS_XML = (Path(__file__).parent / "fixtures" / "remote_command_list.xml").read_text()


def _client(hass: HomeAssistant) -> SonyBlurayClient:
    return SonyBlurayClient(
        async_get_clientsession(hass), HOST, MAC, "MediaRemote:homeassistant01", "HomeAssistant"
    )


@pytest.mark.parametrize(
    ("ports", "power"),
    [
        ({10000, 50001, 50002}, PowerState.ON),
        ({10000, 50002}, PowerState.HALF_ON),
        ({10000}, PowerState.STANDBY),
        (set(), PowerState.UNREACHABLE),
    ],
)
def test_fingerprint(ports: set[int], power: PowerState) -> None:
    assert fingerprint(frozenset(ports)) == power


def test_command_list_is_read_from_the_player() -> None:
    commands = parse_command_list(COMMANDS_XML)
    assert len(commands) == 43
    assert commands["Power"] == "AAAAAwAAHFoAAAAVAw=="
    assert commands["Confirm"] == "AAAAAwAAHFoAAAA9Aw=="
    assert {"TopMenu", "PopUpMenu", "Eject", "Play", "Pause", "Next", "Prev"} <= set(commands)


def test_mac_and_magic_packet() -> None:
    assert normalize_mac("04-5D-4B-CB-C7-7C") == MAC
    assert normalize_mac("045d4bcbc77c") == MAC
    with pytest.raises(BlurayError):
        normalize_mac("not a mac")
    packet = magic_packet(MAC)
    assert len(packet) == 102
    assert packet[:6] == b"\xff" * 6
    assert packet[6:12] == bytes.fromhex("045d4bcbc77c")


async def test_key_names_ignore_case(hass: HomeAssistant) -> None:
    client = _client(hass)
    client.commands = parse_command_list(COMMANDS_XML)
    assert client.code_for("topmenu") == client.commands["TopMenu"]
    assert client.code_for("AAAAAwAAHFoAAAA9Aw==") == "AAAAAwAAHFoAAAA9Aw=="
    with pytest.raises(BlurayError):
        client.code_for("Volume")


async def test_status_reads_playback_when_on(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, monkeypatch
) -> None:
    client = _client(hass)

    async def ports(port: int) -> bool:
        return port in (10000, 50002)

    monkeypatch.setattr(client, "async_port_open", ports)
    aioclient_mock.post(
        f"http://{HOST}:10000/sony/avContent",
        json={"id": 1, "result": [[{"source": "BD", "uri": "bd:", "stateInfo": {"state": "PAUSED"}}]]},
    )
    status = await client.async_get_status()
    assert status.power == PowerState.HALF_ON
    assert (status.playback, status.source) == ("PAUSED", "BD")


async def test_status_in_standby_does_not_ask_for_playback(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, monkeypatch
) -> None:
    client = _client(hass)

    async def ports(port: int) -> bool:
        return port == 10000

    monkeypatch.setattr(client, "async_port_open", ports)
    status = await client.async_get_status()
    assert status.power == PowerState.STANDBY
    assert aioclient_mock.call_count == 0


async def test_ircc_sends_soap_with_device_id(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    client = _client(hass)
    client.commands = parse_command_list(COMMANDS_XML)
    aioclient_mock.post(f"http://{HOST}:50001/upnp/control/IRCC", text="")
    await client.async_send_key("Confirm")
    _method, _url, body, headers = aioclient_mock.mock_calls[0]
    assert "<IRCCCode>AAAAAwAAHFoAAAA9Aw==</IRCCCode>" in body
    assert headers["SOAPACTION"] == '"urn:schemas-sony-com:service:IRCC:1#X_SendIRCC"'
    assert headers["X-CERS-DEVICE-ID"] == "MediaRemote:homeassistant01"


async def test_api_error_is_raised(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    client = _client(hass)
    aioclient_mock.post(
        f"http://{HOST}:10000/sony/system", json={"id": 1, "error": [3, "Illegal Argument"]}
    )
    with pytest.raises(BlurayError):
        await client.async_api("system", "setPowerStatus", [{"status": "standby"}], "1.1")


async def test_register_asks_for_pin(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    client = _client(hass)
    aioclient_mock.get(f"http://{HOST}:50002/register", status=401)
    with pytest.raises(PairingRequired):
        await client.async_register()
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"http://{HOST}:50002/register", status=200)
    await client.async_register("1234")
    _method, url, _body, headers = aioclient_mock.mock_calls[0]
    assert url.query["registrationType"] == "new"
    assert headers["Authorization"] == "Basic OjEyMzQ="


async def test_wake_sends_one_unicast_packet(hass: HomeAssistant, monkeypatch) -> None:
    client = _client(hass)
    sent: list[tuple[bytes, tuple]] = []

    class Transport:
        def sendto(self, data, addr):
            sent.append((data, addr))

        def close(self):
            pass

    async def endpoint(*args, **kwargs):
        return Transport(), None

    monkeypatch.setattr(hass.loop, "create_datagram_endpoint", endpoint)
    await client.async_wake()
    assert sent == [(magic_packet(MAC), (HOST, 9))]
