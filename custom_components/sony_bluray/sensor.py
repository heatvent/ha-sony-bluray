"""Diagnostic sensor: on, starting, half-on, stopping, standby or unreachable."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import POWER_STATES
from .coordinator import BlurayConfigEntry
from .entity import BlurayEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BlurayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([BlurayStatusSensor(entry.runtime_data)])


class BlurayStatusSensor(BlurayEntity, SensorEntity):
    _attr_translation_key = "player_status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = POWER_STATES
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "player_status")

    @property
    def available(self) -> bool:
        # Shows "unreachable" itself instead of going unavailable.
        return True

    @property
    def native_value(self) -> str:
        return self.coordinator.power.value

    @property
    def extra_state_attributes(self) -> dict:
        data = self.coordinator.data
        ports = sorted(data.open_ports) if data else []
        return {"open_ports": ports}
