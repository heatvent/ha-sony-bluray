# Changelog

## 1.0.0 - 2026-11-27

- First release, tested against a UBP-X800 on firmware M36.R.0345.
- Media player: on with one unicast Wake-on-LAN packet; off with the remote's Power key, or the port 10000 power-off when remote control is down. Play, pause, stop, next and previous use remote keys, and when the player is half-on, pause, stop and skip use the port 10000 API.
- Remote: sends the player's own keys by name, read from the player.
- Status sensor: on, starting, half-on (no remote control), turning off, standby or unreachable, from the ports the player answers on.
- Unreachable shows as unavailable, not off. No Wake-on-LAN retries, and no Power toggle while the player is starting.
- Setup reads the MAC address from the player, reuses an existing device ID, and can pair with a PIN.
