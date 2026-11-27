"""Setup dialog."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.sony_bluray.const import DOMAIN

HOST = "192.0.2.10"
MAC = "04:5d:4b:cb:c7:7c"
SYSTEM_URL = f"http://{HOST}:10000/sony/system"
REGISTER_URL = f"http://{HOST}:50002/register"
FORM = {"host": HOST, "mac": "", "device_id": "MediaRemote:homeassistant01", "nickname": "HomeAssistant"}


@pytest.fixture(autouse=True)
def no_setup():
    """The flow is tested alone; setting up the entry is not."""
    with patch("custom_components.sony_bluray.async_setup_entry", return_value=True):
        yield


def _system_info(aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(
        SYSTEM_URL,
        json={"id": 1, "result": [{"macAddr": MAC, "version": "M36.R.0345"}]},
    )


async def _start(hass: HomeAssistant) -> str:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    return result["flow_id"]


async def test_setup_reads_the_mac_and_skips_pairing(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    _system_info(aioclient_mock)
    flow_id = await _start(hass)
    result = await hass.config_entries.flow.async_configure(flow_id, FORM)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["mac"] == MAC
    assert result["data"]["device_id"] == "MediaRemote:homeassistant01"
    assert result["data"]["sw_version"] == "M36.R.0345"
    assert result["result"].unique_id == MAC
    # No register call: the device id is reused.
    assert all(call[1].port != 50002 for call in aioclient_mock.mock_calls)


async def test_pairing_with_pin(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    _system_info(aioclient_mock)
    aioclient_mock.get(REGISTER_URL, status=401)
    flow_id = await _start(hass)
    result = await hass.config_entries.flow.async_configure(flow_id, {**FORM, "pair": True})
    assert result["step_id"] == "pin"
    aioclient_mock.clear_requests()
    aioclient_mock.get(REGISTER_URL, status=200)
    result = await hass.config_entries.flow.async_configure(flow_id, {"pin": "1234"})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_unreachable_without_mac(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(SYSTEM_URL, exc=TimeoutError)
    flow_id = await _start(hass)
    result = await hass.config_entries.flow.async_configure(flow_id, FORM)
    assert result["errors"] == {"base": "cannot_connect"}


async def test_unreachable_with_mac_is_allowed(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(SYSTEM_URL, exc=TimeoutError)
    flow_id = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        flow_id, {**FORM, "mac": "04-5D-4B-CB-C7-7C"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["mac"] == MAC


async def test_same_player_twice_is_refused(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id=MAC, data={"host": HOST, "mac": MAC}).add_to_hass(hass)
    _system_info(aioclient_mock)
    flow_id = await _start(hass)
    result = await hass.config_entries.flow.async_configure(flow_id, FORM)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
