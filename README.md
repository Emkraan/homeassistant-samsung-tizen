<div align="center">

<img src="https://raw.githubusercontent.com/Emkraan/homeassistant-samsung-tizen/main/.github/homeassistant-samsung-tizen.png" width="160" alt="Samsung Tizen TV">

# Samsung Tizen TV for Home Assistant

Know which app is on screen, and a TV that is off reads off, not unavailable.

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Emkraan&repository=homeassistant-samsung-tizen&category=integration)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![Release](https://img.shields.io/github/v/release/Emkraan/homeassistant-samsung-tizen)](https://github.com/Emkraan/homeassistant-samsung-tizen/releases)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

**This is an unofficial integration and is not affiliated with or endorsed by Samsung.**

</div>

## Contents

- [Why](#why)
- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Configuration](#configuration)
- [Entities](#entities)
- [Services](#services)
- [Automations](#automations)
- [Troubleshooting](#troubleshooting)
- [How it works](#how-it-works)
- [License](#license)

## Why

The Samsung integrations built into Home Assistant cannot tell you which app is playing. They keep the last HDMI input as the source, so a TV showing YouTube still reads as the old input. Automations that decide "is the TV on the cameras input, or on an app" guess wrong. This integration asks the TV directly which app is running and visible.

## Features

- What is on screen (`Input` sensor, media player `source`): an app, or the selected input (`TV`, `HDMI1` to `HDMI4`) once IP Control is paired, and which apps are running.
- Exact input selection: `media_player.select_source` with `HDMI2` goes straight to HDMI 2 and returns only once the TV has stayed on it. It fails if the TV did not switch, so an automation can tell.
- Power: Wake-on-LAN to turn on (the power key is pressed once only if the TV is still awake but not on after 20 seconds), the power key to turn off, and the raw `PowerState` (on or standby). With IP Control paired, power uses on and off commands that cannot toggle, and a TV in standby wakes at once.
- A TV that is off or unreachable reads `off` on every entity. Nothing goes unavailable and the entry always loads.
- A 5 second TCP probe notices power changes in seconds; the state poll is 10 seconds.
- Volume, mute and volume steps (on the media player), aspect ratio select, remote keys (buttons and the `remote` entity), typed text.
- Launch and close any app by id, and pick installed apps as media player sources.
- Cast a media URL or a Home Assistant media source to the TV (DLNA), with play, pause, stop and seek.
- Vendors its client library, so there is no package to break on a Home Assistant update.

## Requirements

- A Samsung Tizen TV (2016 and later) on the same network as Home Assistant, with token pairing (reported by the TV).
- Home Assistant 2025.1.0 or newer.
- On the TV, network standby (Power On with Mobile or Wake on LAN) enabled if you want Home Assistant to turn it on.

## Installation

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Emkraan&repository=homeassistant-samsung-tizen&category=integration)

1. In HACS, add `Emkraan/homeassistant-samsung-tizen` as a custom repository of type Integration.
2. Download it and restart Home Assistant.

## Configuration

1. Turn the TV on. Add the integration under Settings, Devices and services, and enter the TV address.
2. Select Submit, then press Allow on the TV when it asks to let Home Assistant connect.

### Pair IP Control (recommended)

IP Control is a second local interface that selects and reports the exact input. Without it the TV does not say which HDMI input is on, and the HDMI key only moves to the next one.

1. On the TV, enable IP Remote (Settings, All Settings, Connection, Network, Expert Settings). Turn the TV on and leave it on an input or live TV.
2. In Home Assistant open the integration, choose Reconfigure on the TV, then Pair IP Control.
3. Select Submit, then press Allow on the TV.

Some TVs keep one IP Control token, so pairing another app replaces this one. A repair notice appears when that happens; pair again to fix it.

Options let you add more app ids (one per line as `id` or `id=Name`) and set the Wake-on-LAN broadcast address.

## Entities

| Entity | What it is |
|---|---|
| Media player | State, volume, mute, source (app or input), play media, power |
| Input sensor | App on screen, else the selected input (IP Control), else the optional input entity's state, else `External input`; `off` when off |
| Active app sensor | App name on screen, `none` on an input or live TV, `off` when off |
| App on screen | On while an app is visible |
| Running apps | Count and names of running apps |
| Power state | `on`, `standby` or `off` |
| Reachable | Diagnostic: the TV answers on the network |
| Aspect ratio | Select |
| Home, Back, Source, HDMI, Menu | Key buttons |
| Remote | `remote.send_command` with any key |

## Services

`samsung_tizen.send_key`, `launch_app`, `close_app` and `send_text`, all targeting the media player.

`launch_app` and `close_app` return once the TV reports the app on screen, or gone, so the next step of a script can rely on the state. An app that does not get there within 8 seconds does not fail the call; check `app_id` or `running_apps` when it matters.

## Automations

Only switch the TV to another input when no app is on screen:

```yaml
conditions:
  - condition: state
    entity_id: binary_sensor.tv_app_on_screen
    state: "off"
```

Show an input, whatever the TV was doing:

```yaml
actions:
  - action: media_player.turn_on
    target:
      entity_id: media_player.tv
  - action: media_player.select_source
    target:
      entity_id: media_player.tv
    data:
      source: HDMI2
```

## Troubleshooting

- `External input` instead of an HDMI name, or no HDMI1 to HDMI4 in the source list: IP Control is not paired.
- IP Control did not answer: enable IP Remote on the TV and turn the TV on. Not every model has it.

- "The request was not allowed on the TV": the TV also answers this when nobody presses Allow before its prompt disappears (after about 20 to 45 seconds). Submit again and press Allow while the prompt is shown.
- Pairing times out: press Allow within 45 seconds, then try again. If the prompt never shows, check Settings, General, External Device Manager, Device Connect Manager on the TV.
- The TV shows `on` while its screen is off: some commercial displays report a blank `PowerState` when awake on the network but not on. The integration reads a blank value as `standby` (a missing value still means `on`), so `turn_on` wakes it.
- The TV will not turn on: enable network standby, and set the broadcast address in the options if the TV is on another subnet.
- A new app does not show as a source: add its id in the options.

## How it works

Local interfaces only, no cloud: the HTTP API on port 8001 (device facts, app state, launch and close), the DLNA renderer on port 9197 (volume, mute, aspect ratio, casting) the paired WebSocket on port 8002 (remote keys and text), and, when paired, IP Control on port 1516, or 1515 on 2019 and earlier models (input and power). The TV closes an IP Control connection after every answer, so each request opens its own. A TV that is still booting accepts an input command and then returns to its last input, so the integration reads the input back and sends the command again until the TV stays on it. The apps tracked are a catalog of known ids plus your own; the TV answers 404 for an app it does not have.

## License

This project is licensed under the Apache License 2.0 - see [LICENSE](LICENSE) and [NOTICE](NOTICE).
