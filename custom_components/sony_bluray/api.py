"""Talks to a Sony Blu-ray player over the network.

Three services are used:

* IRCC on port 50001: remote control keys. Only up while the player is fully on.
* CERS on port 50002: pairing and the player's own list of key names and codes.
* The JSON API on port 10000: answers in standby too. Power status there is not
  trusted (it says "active" in standby), but playback state, power off and
  play/pause/stop/skip work without IRCC.

Which of these ports answer tells the power state (see ``fingerprint``).
"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass, field
import logging
import re
import socket
from typing import Any
from xml.etree import ElementTree

import aiohttp

from .const import PORT_API, PORT_CERS, PORT_IRCC, PORT_WOL, PowerState

_LOGGER = logging.getLogger(__name__)

_TIMEOUT = aiohttp.ClientTimeout(total=5)
_PORT_TIMEOUT = 1.5
_IRCC_ACTION = '"urn:schemas-sony-com:service:IRCC:1#X_SendIRCC"'
_IRCC_BODY = (
    '<?xml version="1.0"?>'
    '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
    's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
    "<s:Body>"
    '<u:X_SendIRCC xmlns:u="urn:schemas-sony-com:service:IRCC:1">'
    "<IRCCCode>{code}</IRCCCode>"
    "</u:X_SendIRCC>"
    "</s:Body>"
    "</s:Envelope>"
)
_MAC_RE = re.compile(r"^[0-9a-f]{2}([:-]?[0-9a-f]{2}){5}$", re.IGNORECASE)


class BlurayError(Exception):
    """The player did not do what was asked."""


class PairingRequired(BlurayError):
    """The player shows a PIN on the TV and wants it back."""


class CannotConnect(BlurayError):
    """The player does not answer."""


@dataclass
class PlayerStatus:
    """One look at the player."""

    power: PowerState
    open_ports: frozenset[int] = frozenset()
    playback: str | None = None  # PLAYING, PAUSED, STOPPED, ... from port 10000
    source: str | None = None
    uri: str | None = None
    content: dict[str, Any] = field(default_factory=dict)


def fingerprint(open_ports: frozenset[int] | set[int]) -> PowerState:
    """Power state from the ports that answer.

    on       10000 50001 50002 (+ 50202, 52323)
    half-on  10000 50002, no 50001: on at its home screen, but IRCC never started
    standby  10000 (+ 50202, sometimes 52323), no 50002
    """
    if PORT_IRCC in open_ports:
        return PowerState.ON
    if PORT_CERS in open_ports:
        return PowerState.HALF_ON
    if PORT_API in open_ports:
        return PowerState.STANDBY
    return PowerState.UNREACHABLE


def normalize_mac(mac: str) -> str:
    """aa:bb:cc:dd:ee:ff, or BlurayError for anything else."""
    mac = mac.strip()
    if not _MAC_RE.match(mac):
        raise BlurayError(f"Not a MAC address: {mac!r}")
    digits = re.sub(r"[^0-9a-fA-F]", "", mac).lower()
    return ":".join(digits[i : i + 2] for i in range(0, 12, 2))


def magic_packet(mac: str) -> bytes:
    """Wake-on-LAN magic packet for a MAC address."""
    raw = bytes.fromhex(normalize_mac(mac).replace(":", ""))
    return b"\xff" * 6 + raw * 16


def parse_command_list(xml_text: str) -> dict[str, str]:
    """Key name -> IRCC code, from CERS getRemoteCommandList."""
    try:
        root = ElementTree.fromstring(xml_text)
    except ElementTree.ParseError as err:
        raise BlurayError(f"Unreadable command list: {err}") from err
    commands: dict[str, str] = {}
    for item in root.iter("command"):
        name, value = item.get("name"), item.get("value")
        if name and value and item.get("type", "ircc") == "ircc":
            commands[name] = value
    return commands


class SonyBlurayClient:
    """Async client for one player. Uses Home Assistant's aiohttp session."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        mac: str | None,
        device_id: str,
        nickname: str,
    ) -> None:
        self._session = session
        self.host = host
        self.mac = normalize_mac(mac) if mac else None
        self.device_id = device_id
        self.nickname = nickname
        self.commands: dict[str, str] = {}

    # Ports and state

    async def async_port_open(self, port: int) -> bool:
        try:
            _reader, writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, port), _PORT_TIMEOUT
            )
        except (OSError, TimeoutError):
            return False
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass
        return True

    async def async_open_ports(self) -> frozenset[int]:
        ports = (PORT_API, PORT_IRCC, PORT_CERS)
        results = await asyncio.gather(*(self.async_port_open(p) for p in ports))
        return frozenset(p for p, is_open in zip(ports, results, strict=True) if is_open)

    async def async_get_status(self) -> PlayerStatus:
        open_ports = await self.async_open_ports()
        status = PlayerStatus(power=fingerprint(open_ports), open_ports=open_ports)
        if PORT_API in open_ports and status.power != PowerState.STANDBY:
            try:
                info = await self.async_playing_content()
            except BlurayError as err:
                _LOGGER.debug("No playback info from %s: %s", self.host, err)
            else:
                status.content = info
                status.playback = (info.get("stateInfo") or {}).get("state") or None
                status.source = info.get("source") or None
                status.uri = info.get("uri") or None
        return status

    # Port 10000 JSON API

    async def async_api(
        self, service: str, method: str, params: list[Any], version: str
    ) -> Any:
        url = f"http://{self.host}:{PORT_API}/sony/{service}"
        payload = {"method": method, "id": 1, "params": params, "version": version}
        try:
            async with self._session.post(url, json=payload, timeout=_TIMEOUT) as resp:
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise CannotConnect(f"{method}: {err}") from err
        if not isinstance(data, dict):
            raise BlurayError(f"{method}: unexpected reply {data!r}")
        if "error" in data:
            raise BlurayError(f"{method}: {data['error']}")
        return data.get("result")

    async def async_system_information(self) -> dict[str, Any]:
        result = await self.async_api("system", "getSystemInformation", [], "1.3")
        return result[0] if result else {}

    async def async_power_settings(self) -> dict[str, str]:
        result = await self.async_api(
            "system", "getPowerSettings", [{"target": ""}], "1.0"
        )
        items = result[0] if result else []
        return {i.get("target"): i.get("currentValue") for i in items if i.get("target")}

    async def async_playing_content(self) -> dict[str, Any]:
        result = await self.async_api("avContent", "getPlayingContentInfo", [{}], "1.2")
        if result and result[0]:
            return result[0][0]
        return {}

    # CERS (port 50002)

    def _cers_headers(self, pin: str | None = None) -> dict[str, str]:
        headers = {
            "X-CERS-DEVICE-ID": self.device_id,
            "X-CERS-DEVICE-INFO": f"HomeAssistant/{self.nickname}",
        }
        if pin:
            token = base64.b64encode(f":{pin}".encode()).decode()
            headers["Authorization"] = f"Basic {token}"
        return headers

    async def async_register(self, pin: str | None = None) -> None:
        """Register this device id. PairingRequired: a PIN is on the TV now."""
        params = {
            "name": self.nickname,
            "registrationType": "new" if pin else "initial",
            "deviceId": self.device_id,
            "wolSupport": "true",
        }
        url = f"http://{self.host}:{PORT_CERS}/register"
        try:
            async with self._session.get(
                url, params=params, headers=self._cers_headers(pin), timeout=_TIMEOUT
            ) as resp:
                if resp.status == 401:
                    raise PairingRequired
                if resp.status >= 400:
                    raise BlurayError(f"register: HTTP {resp.status}")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise CannotConnect(f"register: {err}") from err

    async def async_load_commands(self) -> dict[str, str]:
        url = f"http://{self.host}:{PORT_CERS}/getRemoteCommandList"
        try:
            async with self._session.get(
                url, headers=self._cers_headers(), timeout=_TIMEOUT
            ) as resp:
                if resp.status >= 400:
                    raise BlurayError(f"getRemoteCommandList: HTTP {resp.status}")
                text = await resp.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise CannotConnect(f"getRemoteCommandList: {err}") from err
        commands = parse_command_list(text)
        if commands:
            self.commands = commands
        return commands

    # IRCC (port 50001)

    def code_for(self, key: str) -> str:
        """IRCC code for a key name (any case), or the code itself."""
        if key in self.commands:
            return self.commands[key]
        folded = key.casefold()
        for name, code in self.commands.items():
            if name.casefold() == folded:
                return code
        if key.endswith("=") and len(key) >= 16:
            return key  # a raw IRCC code
        raise BlurayError(f"Unknown key {key!r}")

    async def async_send_ircc(self, code: str) -> None:
        url = f"http://{self.host}:{PORT_IRCC}/upnp/control/IRCC"
        headers = {
            "SOAPACTION": _IRCC_ACTION,
            "Content-Type": 'text/xml; charset="utf-8"',
            **self._cers_headers(),
        }
        try:
            async with self._session.post(
                url, data=_IRCC_BODY.format(code=code), headers=headers, timeout=_TIMEOUT
            ) as resp:
                if resp.status >= 400:
                    raise BlurayError(f"IRCC: HTTP {resp.status}")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise CannotConnect(f"IRCC: {err}") from err

    async def async_send_key(self, key: str) -> None:
        await self.async_send_ircc(self.code_for(key))

    # Wake-on-LAN

    async def async_wake(self) -> None:
        """Send ONE unicast magic packet to the player.

        Never broadcast and never repeated: a packet that lands while the player
        is booting or half-on can put it back into standby.
        """
        if not self.mac:
            raise BlurayError("No MAC address to wake the player")
        packet = magic_packet(self.mac)
        loop = asyncio.get_running_loop()
        transport, _ = await loop.create_datagram_endpoint(
            asyncio.DatagramProtocol, family=socket.AF_INET
        )
        try:
            transport.sendto(packet, (self.host, PORT_WOL))
        finally:
            transport.close()
