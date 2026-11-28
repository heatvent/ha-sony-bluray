# Sony Blu-ray Player

A Home Assistant integration for Sony network Blu-ray players, written for and tested with the UBP-X800 (firmware M36.R.0345). It works over the local network only, with no cloud.

Not affiliated with or endorsed by Sony.

## What you get

- **Media player.** On, off, play, pause, stop, next and previous. The state comes from which network services the player answers on, plus its playback state.
- **Remote.** `remote.send_command` with the player's own key names, which are read from the player: `Up`, `Down`, `Left`, `Right`, `Confirm`, `Return`, `Home`, `Options`, `TopMenu`, `PopUpMenu`, `Eject`, `Display`, `Audio`, `SubTitle`, colors, numbers and more. The remote entity's `keys` attribute lists them. Names are not case-sensitive.
- **Status sensor (diagnostic).** One of these states:

| State | Meaning |
|---|---|
| On | Fully on; remote keys work |
| Starting | Woken by Home Assistant and still booting |
| Half-on (no remote control) | On at its home screen, but its remote control service never started. Only a restart at the player clears it. Play, pause, stop and skip still work. |
| Turning off | Power off sent, not yet in standby |
| Standby | Off, with Quick Start keeping the network up |
| Unreachable | No answer at all. The media player and remote show unavailable, not off. |

## Power

- **On** sends one Wake-on-LAN packet to the player's own address (unicast, port 9), and nothing more. It is never repeated and never broadcast. A packet that arrives while the player is booting or half-on can put it back into standby, so turning on does nothing while the player is starting or already on.
- **Off** sends the remote's Power key when remote control is up; the player reaches standby in about 3 seconds. When the player is half-on, it uses the power-off call on port 10000 instead. Power is a toggle, so nothing is sent while the player is starting or already turning off.
- The player turns itself off after 30 minutes without use. This can't be changed.

## Setup

On the player, turn on **Quick Start**, **Remote Start**, and **Auto Home Network Access Permission**.

In Home Assistant: **Settings**, **Devices & services**, **Add integration**, **Sony Blu-ray Player**.

- **Host**: the player's IP address. A fixed address (DHCP reservation) is best.
- **MAC address**: leave it empty to read it from the player. Fill it in if the player is unreachable during setup.
- **Device ID** and **Name shown on the player**: the identity Home Assistant uses on the player. If Home Assistant is already registered on the player, keep the same device ID and no pairing is needed.
- **Pair now**: only for the first time. The player has to be fully on. It shows a PIN on the TV, and Home Assistant then asks for it.

## How it talks to the player

| Port | Used for |
|---|---|
| 10000 | JSON API: system information, playback state, pause, stop, skip, power off. Answers in standby too. |
| 50001 | IRCC: remote keys. Only up while the player is fully on. |
| 50002 | Pairing and the list of key names. Up while the player is on or half-on. |

Which of these answer gives the state: 10000, 50001 and 50002 = on; 10000 and 50002 = half-on; 10000 only = standby; none = unreachable. Port 10000 reports "active" even in standby, so its power status is not used.

## Install

Add `https://github.com/heatvent/ha-sony-bluray` as a custom repository of type **Integration** in the Marketplace, install **Sony Blu-ray Player**, and restart Home Assistant.

## Examples

```yaml
action: remote.send_command
target:
  entity_id: remote.blu_ray_player_remote
data:
  command: [TopMenu]
```

```yaml
action: remote.send_command
target:
  entity_id: remote.blu_ray_player_remote
data:
  command: [Down, Down, Confirm]
  delay_secs: 0.5
```

## Support

- Repository: [github.com/heatvent/ha-sony-bluray](https://github.com/heatvent/ha-sony-bluray)
- Issues: [github.com/heatvent/ha-sony-bluray/issues](https://github.com/heatvent/ha-sony-bluray/issues)

## Credits

Written by heatvent, developed with [Claude Code](https://claude.com/claude-code).

## License

[MIT](LICENSE). Sony is a trademark of Sony Group Corporation, used only to identify the players it works with.
