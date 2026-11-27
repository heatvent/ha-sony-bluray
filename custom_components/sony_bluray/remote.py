"""Remote: send the player's own keys by name (Up, Confirm, TopMenu, Eject, ...)."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from homeassistant.components.remote import (
    ATTR_DELAY_SECS,
    ATTR_NUM_REPEATS,
    DEFAULT_DELAY_SECS,
    RemoteEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PowerState
from .coordinator import BlurayConfigEntry
from .entity import BlurayEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BlurayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([BlurayRemote(entry.runtime_data)])


class BlurayRemote(BlurayEntity, RemoteEntity):
    _attr_translation_key = "remote"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "remote")

    @property
    def is_on(self) -> bool:
        return self.coordinator.power in (
            PowerState.ON,
            PowerState.HALF_ON,
            PowerState.STARTING,
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"keys": sorted(self.coordinator.client.commands)}

    async def async_turn_on(self, activity: str | None = None, **kwargs: Any) -> None:
        await self.coordinator.async_turn_on()

    async def async_turn_off(self, activity: str | None = None, **kwargs: Any) -> None:
        await self.coordinator.async_turn_off()

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        await self.coordinator.async_send_keys(
            list(command),
            repeats=kwargs.get(ATTR_NUM_REPEATS, 1),
            delay=kwargs.get(ATTR_DELAY_SECS, DEFAULT_DELAY_SECS),
        )
