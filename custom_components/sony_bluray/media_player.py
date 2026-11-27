"""Media player: power, play, pause, stop and skip."""

from __future__ import annotations

from typing import Any

from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PowerState
from .coordinator import BlurayConfigEntry
from .entity import BlurayEntity

_PLAYBACK = {
    "PLAYING": MediaPlayerState.PLAYING,
    "PAUSED": MediaPlayerState.PAUSED,
    "STOPPED": MediaPlayerState.IDLE,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BlurayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([BlurayMediaPlayer(entry.runtime_data)])


class BlurayMediaPlayer(BlurayEntity, MediaPlayerEntity):
    _attr_name = None
    _attr_supported_features = (
        MediaPlayerEntityFeature.TURN_ON
        | MediaPlayerEntityFeature.TURN_OFF
        | MediaPlayerEntityFeature.PLAY
        | MediaPlayerEntityFeature.PAUSE
        | MediaPlayerEntityFeature.STOP
        | MediaPlayerEntityFeature.NEXT_TRACK
        | MediaPlayerEntityFeature.PREVIOUS_TRACK
    )

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "media_player")

    @property
    def state(self) -> MediaPlayerState | None:
        power = self.coordinator.power
        if power in (PowerState.STANDBY, PowerState.STOPPING):
            return MediaPlayerState.OFF
        if power == PowerState.STARTING:
            return MediaPlayerState.ON
        playback = self.coordinator.data.playback if self.coordinator.data else None
        return _PLAYBACK.get(playback or "", MediaPlayerState.ON)

    @property
    def source(self) -> str | None:
        data = self.coordinator.data
        return data.source if data and self.state != MediaPlayerState.OFF else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "player_status": self.coordinator.power.value,
            "remote_control": self.coordinator.remote_control_up,
        }

    async def async_turn_on(self) -> None:
        await self.coordinator.async_turn_on()

    async def async_turn_off(self) -> None:
        await self.coordinator.async_turn_off()

    async def async_media_play(self) -> None:
        await self.coordinator.async_playback("Play")

    async def async_media_pause(self) -> None:
        await self.coordinator.async_playback("Pause")

    async def async_media_stop(self) -> None:
        await self.coordinator.async_playback("Stop")

    async def async_media_next_track(self) -> None:
        await self.coordinator.async_playback("Next")

    async def async_media_previous_track(self) -> None:
        await self.coordinator.async_playback("Prev")
