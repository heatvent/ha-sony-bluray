"""Base entity: one device per player, keyed by its MAC address."""

from __future__ import annotations

from homeassistant.const import CONF_MAC
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, PowerState
from .coordinator import BlurayCoordinator


class BlurayEntity(CoordinatorEntity[BlurayCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: BlurayCoordinator, key: str) -> None:
        super().__init__(coordinator)
        mac = coordinator.config_entry.data[CONF_MAC]
        self._attr_unique_id = f"{mac}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, mac)},
            connections={(CONNECTION_NETWORK_MAC, mac)},
            manufacturer="Sony",
            model="Blu-ray player",
            name="Blu-ray Player",
            sw_version=coordinator.config_entry.data.get("sw_version"),
        )

    @property
    def available(self) -> bool:
        """Unavailable, not off, when the player does not answer at all."""
        return super().available and self.coordinator.power != PowerState.UNREACHABLE
