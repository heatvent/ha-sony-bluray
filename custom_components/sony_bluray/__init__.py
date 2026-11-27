"""Sony Blu-ray player (IRCC, CERS and the port 10000 API)."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_MAC, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SonyBlurayClient
from .const import CONF_DEVICE_ID, CONF_NICKNAME, DEFAULT_DEVICE_ID, DEFAULT_NICKNAME
from .coordinator import BlurayConfigEntry, BlurayCoordinator

PLATFORMS = [Platform.MEDIA_PLAYER, Platform.REMOTE, Platform.SENSOR]


def make_client(hass: HomeAssistant, data: dict) -> SonyBlurayClient:
    return SonyBlurayClient(
        async_get_clientsession(hass),
        data[CONF_HOST],
        data.get(CONF_MAC),
        data.get(CONF_DEVICE_ID, DEFAULT_DEVICE_ID),
        data.get(CONF_NICKNAME, DEFAULT_NICKNAME),
    )


async def async_setup_entry(hass: HomeAssistant, entry: BlurayConfigEntry) -> bool:
    coordinator = BlurayCoordinator(hass, entry, make_client(hass, dict(entry.data)))
    # An unreachable player is a state ("unreachable"), not a setup failure.
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BlurayConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
