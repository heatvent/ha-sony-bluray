"""Entities and the power rules, with a fake player."""

from __future__ import annotations

from pathlib import Path

import pytest

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sony_bluray import coordinator as coord_module
from custom_components.sony_bluray.api import (
    BlurayError,
    PlayerStatus,
    SonyBlurayClient,
    fingerprint,
    parse_command_list,
)
from custom_components.sony_bluray.const import DOMAIN

COMMANDS = parse_command_list(
    (Path(__file__).parent / "fixtures" / "remote_command_list.xml").read_text()
)
MAC = "04:5d:4b:cb:c7:7c"
PLAYER = "media_player.blu_ray_player"
REMOTE = "remote.blu_ray_player_remote"
STATUS = "sensor.blu_ray_player_status"
ON, HALF_ON, STANDBY, GONE = {10000, 50001, 50002}, {10000, 50002}, {10000}, set()


class FakePlayer(SonyBlurayClient):
    """Answers from `ports` and records what was sent."""

    def __init__(self) -> None:
        super().__init__(None, "192.0.2.10", MAC, "MediaRemote:homeassistant01", "HomeAssistant")
        self.ports: set[int] = set(STANDBY)
        self.playback = "STOPPED"
        self.wakes = 0
        self.keys: list[str] = []
        self.api_calls: list[str] = []

    async def async_get_status(self) -> PlayerStatus:
        ports = frozenset(self.ports)
        status = PlayerStatus(power=fingerprint(ports), open_ports=ports)
        if 50002 in ports:
            status.playback = self.playback
        return status

    async def async_load_commands(self) -> dict[str, str]:
        if 50002 not in self.ports:
            raise BlurayError("CERS down")
        self.commands = dict(COMMANDS)
        return self.commands

    async def async_send_ircc(self, code: str) -> None:
        if 50001 not in self.ports:
            raise BlurayError("IRCC down")
        self.keys.append(next(n for n, c in COMMANDS.items() if c == code))

    async def async_api(self, service, method, params, version):
        self.api_calls.append(method)
        return []

    async def async_wake(self) -> None:
        self.wakes += 1


@pytest.fixture
async def player(hass: HomeAssistant, monkeypatch) -> FakePlayer:
    monkeypatch.setattr(coord_module, "STARTING_POLL_SEC", 0.01)
    fake = FakePlayer()
    monkeypatch.setattr("custom_components.sony_bluray.make_client", lambda hass, data: fake)
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=MAC, data={"host": "192.0.2.10", "mac": MAC}
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    fake.entry = entry
    return fake


async def _refresh(hass: HomeAssistant, fake: FakePlayer) -> None:
    await fake.entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


def _state(hass: HomeAssistant, entity_id: str) -> str:
    return hass.states.get(entity_id).state


async def _call(hass: HomeAssistant, domain: str, service: str, entity_id: str, **data) -> None:
    await hass.services.async_call(
        domain, service, {"entity_id": entity_id, **data}, blocking=True
    )


async def test_states_follow_the_ports(hass: HomeAssistant, player: FakePlayer) -> None:
    assert (_state(hass, PLAYER), _state(hass, STATUS)) == (STATE_OFF, "standby")
    player.ports = set(ON)
    await _refresh(hass, player)
    assert (_state(hass, PLAYER), _state(hass, STATUS)) == ("idle", "on")
    assert hass.states.get(PLAYER).attributes["remote_control"] is True
    player.ports = set(HALF_ON)
    await _refresh(hass, player)
    assert _state(hass, STATUS) == "half_on"
    assert hass.states.get(PLAYER).attributes["remote_control"] is False


async def test_unreachable_is_unavailable_not_off(hass: HomeAssistant, player: FakePlayer) -> None:
    player.ports = set(GONE)
    await _refresh(hass, player)
    assert _state(hass, PLAYER) == STATE_UNAVAILABLE
    assert _state(hass, REMOTE) == STATE_UNAVAILABLE
    assert _state(hass, STATUS) == "unreachable"


async def test_turn_on_sends_one_wake_and_waits(hass: HomeAssistant, player: FakePlayer) -> None:
    await _call(hass, "media_player", "turn_on", PLAYER)
    assert player.wakes == 1
    assert _state(hass, STATUS) == "starting"
    # Booting: CERS first, IRCC later. Still "starting", and no second wake.
    player.ports = set(HALF_ON)
    await _refresh(hass, player)
    assert _state(hass, STATUS) == "starting"
    await _call(hass, "media_player", "turn_on", PLAYER)
    await _call(hass, "remote", "turn_on", REMOTE)
    assert player.wakes == 1
    player.ports = set(ON)
    await _refresh(hass, player)
    assert _state(hass, STATUS) == "on"


async def test_no_wake_when_half_on(hass: HomeAssistant, player: FakePlayer) -> None:
    player.ports = set(HALF_ON)
    await _refresh(hass, player)
    await _call(hass, "media_player", "turn_on", PLAYER)
    assert player.wakes == 0


async def test_start_that_never_gets_remote_control_ends_half_on(
    hass: HomeAssistant, player: FakePlayer, monkeypatch
) -> None:
    monkeypatch.setattr(coord_module, "STARTING_TIMEOUT_SEC", 0)
    await _call(hass, "media_player", "turn_on", PLAYER)
    player.ports = set(HALF_ON)
    await _refresh(hass, player)
    assert _state(hass, STATUS) == "half_on"


async def test_turn_off_uses_ircc_power_when_on(hass: HomeAssistant, player: FakePlayer) -> None:
    player.ports = set(ON)
    await _refresh(hass, player)
    await _call(hass, "media_player", "turn_off", PLAYER)
    assert player.keys == ["Power"]
    assert player.api_calls == []
    assert _state(hass, STATUS) == "stopping"
    # Power is a toggle: a second off while stopping sends nothing.
    await _call(hass, "media_player", "turn_off", PLAYER)
    assert player.keys == ["Power"]


async def test_turn_off_when_half_on_uses_the_api(hass: HomeAssistant, player: FakePlayer) -> None:
    player.ports = set(HALF_ON)
    await _refresh(hass, player)
    await _call(hass, "media_player", "turn_off", PLAYER)
    assert player.keys == []
    assert player.api_calls == ["setPowerStatus"]


async def test_no_power_toggle_while_starting(hass: HomeAssistant, player: FakePlayer) -> None:
    await _call(hass, "media_player", "turn_on", PLAYER)
    player.ports = set(HALF_ON)
    await _refresh(hass, player)
    with pytest.raises(HomeAssistantError):
        await _call(hass, "media_player", "turn_off", PLAYER)
    assert player.keys == [] and player.api_calls == []


async def test_playback_falls_back_to_the_api_when_half_on(
    hass: HomeAssistant, player: FakePlayer
) -> None:
    player.ports = set(HALF_ON)
    await _refresh(hass, player)
    await _call(hass, "media_player", "media_pause", PLAYER)
    await _call(hass, "media_player", "media_next_track", PLAYER)
    assert player.api_calls == ["pausePlayingContent", "setPlayNextContent"]
    with pytest.raises(HomeAssistantError):
        await _call(hass, "media_player", "media_play", PLAYER)


async def test_playback_uses_ircc_when_on(hass: HomeAssistant, player: FakePlayer) -> None:
    player.ports = set(ON)
    await _refresh(hass, player)
    await _call(hass, "media_player", "media_play", PLAYER)
    await _call(hass, "media_player", "media_stop", PLAYER)
    assert player.keys == ["Play", "Stop"]
    assert player.api_calls == []


async def test_remote_sends_keys_by_name(hass: HomeAssistant, player: FakePlayer) -> None:
    player.ports = set(ON)
    await _refresh(hass, player)
    await _call(hass, "remote", "send_command", REMOTE, command=["up", "Confirm"], delay_secs=0)
    assert player.keys == ["Up", "Confirm"]
    assert "TopMenu" in hass.states.get(REMOTE).attributes["keys"]
    with pytest.raises(HomeAssistantError):
        await _call(hass, "remote", "send_command", REMOTE, command=["Volume"])


async def test_remote_keys_need_remote_control(hass: HomeAssistant, player: FakePlayer) -> None:
    player.ports = set(HALF_ON)
    await _refresh(hass, player)
    with pytest.raises(HomeAssistantError, match="half-on"):
        await _call(hass, "remote", "send_command", REMOTE, command=["Up"])
    assert player.keys == []
