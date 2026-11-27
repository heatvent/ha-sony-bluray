"""Polls the player and holds the power and playback logic shared by all entities."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
import time

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .api import BlurayError, PlayerStatus, SonyBlurayClient
from .const import (
    DOMAIN,
    PORT_CERS,
    SCAN_INTERVAL_SEC,
    STARTING_POLL_SEC,
    STARTING_TIMEOUT_SEC,
    STOPPING_TIMEOUT_SEC,
    PowerState,
)

_LOGGER = logging.getLogger(__name__)

# avContent methods on port 10000 used when IRCC is down.
_API_FALLBACK = {
    "Pause": ("pausePlayingContent", [{}], "1.1"),
    "Stop": ("stopPlayingContent", [{}], "1.1"),
    "Next": ("setPlayNextContent", [{}], "1.0"),
    "Prev": ("setPlayPreviousContent", [{}], "1.0"),
}

type BlurayConfigEntry = ConfigEntry[BlurayCoordinator]


class BlurayCoordinator(DataUpdateCoordinator[PlayerStatus]):
    """Status of one player, and what may be sent to it."""

    config_entry: BlurayConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: BlurayConfigEntry, client: SonyBlurayClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=SCAN_INTERVAL_SEC),
        )
        self.client = client
        # Monotonic deadlines while the player starts or stops after our command.
        self._starting_until: float | None = None
        self._stopping_until: float | None = None
        self._watch_task: asyncio.Task | None = None

    # Polling

    async def _async_update_data(self) -> PlayerStatus:
        status = await self.client.async_get_status()
        now = time.monotonic()
        if self._starting_until is not None:
            if status.power == PowerState.ON or now >= self._starting_until:
                self._starting_until = None
            elif status.power in (PowerState.STANDBY, PowerState.HALF_ON):
                # Still booting: ports come up one by one.
                status.power = PowerState.STARTING
        if self._stopping_until is not None:
            if status.power in (PowerState.STANDBY, PowerState.UNREACHABLE):
                self._stopping_until = None
            elif now >= self._stopping_until:
                self._stopping_until = None
            else:
                status.power = PowerState.STOPPING
        if (
            PORT_CERS in status.open_ports
            and not self.client.commands
            and status.power != PowerState.STOPPING
        ):
            try:
                await self.client.async_load_commands()
            except BlurayError as err:
                _LOGGER.debug("Command list not loaded yet: %s", err)
        return status

    @property
    def power(self) -> PowerState:
        return self.data.power if self.data else PowerState.UNREACHABLE

    @property
    def remote_control_up(self) -> bool:
        return self.power == PowerState.ON

    def _watch(self, timeout: float) -> None:
        """Poll quickly for a while after a power command."""
        if self._watch_task is not None and not self._watch_task.done():
            self._watch_task.cancel()
        self._watch_task = self.config_entry.async_create_background_task(
            self.hass, self._async_watch(timeout), f"{DOMAIN} watch power"
        )

    async def _async_watch(self, timeout: float) -> None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            await asyncio.sleep(STARTING_POLL_SEC)
            await self.async_refresh()
            if self._starting_until is None and self._stopping_until is None:
                return

    # Power

    async def async_turn_on(self) -> None:
        """Wake the player with one unicast magic packet, only from standby."""
        power = self.power
        if power in (PowerState.ON, PowerState.STARTING):
            return
        if power == PowerState.HALF_ON:
            # It is on already; another packet could put it into standby.
            _LOGGER.warning(
                "Blu-ray player %s is on but its remote control service did not "
                "start (half-on); it needs a restart at the player",
                self.client.host,
            )
            return
        if power == PowerState.STOPPING:
            raise HomeAssistantError("The Blu-ray player is still turning off")
        try:
            await self.client.async_wake()
        except (BlurayError, OSError) as err:
            raise HomeAssistantError(f"Could not wake the Blu-ray player: {err}") from err
        self._starting_until = time.monotonic() + STARTING_TIMEOUT_SEC
        self._stopping_until = None
        if self.data is not None:
            self.data.power = PowerState.STARTING
            self.async_update_listeners()
        self._watch(STARTING_TIMEOUT_SEC)

    async def async_turn_off(self) -> None:
        """IRCC Power when the remote control is up, else power off on port 10000."""
        power = self.power
        if power in (PowerState.STANDBY, PowerState.STOPPING, PowerState.UNREACHABLE):
            return
        if power == PowerState.STARTING:
            # Power is a toggle; sent while booting it can do the wrong thing.
            raise HomeAssistantError(
                "The Blu-ray player is still starting; turn it off once it is on"
            )
        try:
            if power == PowerState.ON:
                await self.client.async_send_key("Power")
            else:
                await self.client.async_api(
                    "system", "setPowerStatus", [{"status": "off"}], "1.1"
                )
        except BlurayError as err:
            raise HomeAssistantError(f"Could not turn off the Blu-ray player: {err}") from err
        self._stopping_until = time.monotonic() + STOPPING_TIMEOUT_SEC
        self._starting_until = None
        if self.data is not None:
            self.data.power = PowerState.STOPPING
            self.async_update_listeners()
        self._watch(STOPPING_TIMEOUT_SEC)

    # Keys and playback

    async def async_send_keys(
        self, keys: list[str], repeats: int = 1, delay: float = 0.4
    ) -> None:
        if not self.remote_control_up:
            raise HomeAssistantError(self._no_remote_reason())
        if not self.client.commands:
            try:
                await self.client.async_load_commands()
            except BlurayError as err:
                raise HomeAssistantError(f"No key list from the player: {err}") from err
        try:
            codes = [self.client.code_for(key) for key in keys]
        except BlurayError as err:
            known = ", ".join(sorted(self.client.commands))
            raise HomeAssistantError(f"{err}. Known keys: {known}") from err
        try:
            for i in range(max(repeats, 1)):
                for j, code in enumerate(codes):
                    if i or j:
                        await asyncio.sleep(delay)
                    await self.client.async_send_ircc(code)
        except BlurayError as err:
            raise HomeAssistantError(f"Key not sent: {err}") from err

    async def async_playback(self, key: str) -> None:
        """Play, Pause, Stop, Next or Prev: IRCC, else the port 10000 API."""
        if self.remote_control_up:
            await self.async_send_keys([key])
        elif key in _API_FALLBACK and self.power == PowerState.HALF_ON:
            method, params, version = _API_FALLBACK[key]
            try:
                await self.client.async_api("avContent", method, params, version)
            except BlurayError as err:
                raise HomeAssistantError(f"{key} failed: {err}") from err
        else:
            raise HomeAssistantError(self._no_remote_reason())
        await self.async_request_refresh()

    def _no_remote_reason(self) -> str:
        if self.power == PowerState.HALF_ON:
            return (
                "The Blu-ray player is on, but its remote control service did not "
                "start (half-on). Restart the player at the unit."
            )
        if self.power == PowerState.STARTING:
            return "The Blu-ray player is still starting"
        return "The Blu-ray player is off"
