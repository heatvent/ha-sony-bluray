"""Diagnostics download."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_MAC
from homeassistant.core import HomeAssistant

from .api import BlurayError
from .coordinator import BlurayConfigEntry

_REDACT = {CONF_MAC}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: BlurayConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data
    status = coordinator.data
    power_settings: dict[str, Any] | str
    try:
        power_settings = await coordinator.client.async_power_settings()
    except BlurayError as err:
        power_settings = f"unavailable: {err}"
    return {
        "entry": async_redact_data(dict(entry.data), _REDACT),
        "status": (
            {**asdict(status), "open_ports": sorted(status.open_ports)} if status else None
        ),
        "keys": sorted(coordinator.client.commands),
        "power_settings": power_settings,
    }
