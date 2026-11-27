"""Constants for the Sony Blu-ray integration."""

from __future__ import annotations

from enum import StrEnum

DOMAIN = "sony_bluray"

CONF_DEVICE_ID = "device_id"
CONF_NICKNAME = "nickname"
CONF_PIN = "pin"

# Already registered on the user's player; reusing it avoids pairing again.
DEFAULT_DEVICE_ID = "MediaRemote:homeassistant01"
DEFAULT_NICKNAME = "HomeAssistant"

PORT_API = 10000
PORT_IRCC = 50001
PORT_CERS = 50002
PORT_WOL = 9

SCAN_INTERVAL_SEC = 10
# How often to look while the player starts, and for how long it may take
# before a player without remote control counts as half-on.
STARTING_POLL_SEC = 3
STARTING_TIMEOUT_SEC = 90
# After power off, how long before the player must have reached standby.
STOPPING_TIMEOUT_SEC = 20


class PowerState(StrEnum):
    """What the player is doing, from the ports it answers on."""

    ON = "on"
    STARTING = "starting"
    HALF_ON = "half_on"
    STOPPING = "stopping"
    STANDBY = "standby"
    UNREACHABLE = "unreachable"


POWER_STATES = [state.value for state in PowerState]
