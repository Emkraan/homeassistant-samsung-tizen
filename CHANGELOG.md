# Changelog

## 2026.12.9

- Fix: `launch_app` or `close_app` right after another request could fail with "server disconnected" or "bad status line" although the TV did what was asked. The TV closes the connection after every answer without announcing it, and the next command reused that connection. Every request now has its own connection.

## 2026.12.8

- Fix: `launch_app` and `close_app` return once the TV reports the app on screen or gone, and the state is right at that moment. Home Assistant holds back a second refresh within 10 seconds, so a script that closed an app and opened it again worked with a state up to 10 seconds old. An app that does not get there within 8 seconds no longer holds up the call.

## 2026.12.7

- Fix: `select_source` with IP Control switched the TV at once but then ran for 30 seconds and failed. The TV closes the connection after every answer, and the check right after the switch reused that closed connection. Every request now has its own connection.
- A read that gets no answer no longer makes `select_source` send the command again or start its 3 second check over.
- When the pairing prompt is not answered, the message now says so and what to do. The TV reports that case as a refusal.
- The app list is no longer read from disk in the event loop at startup.

## 2026.12.6

- New: IP Control pairing (Reconfigure, then Pair IP Control). The TV and `HDMI1` to `HDMI4` become sources, `select_source` goes straight to the input, and the Input sensor and `source` report the real one.
- `select_source` returns only once the TV has stayed on the input for 3 seconds, and fails if it did not. A booting TV answers an input command as if it worked and then goes back to its last input; the command is sent again until it holds.
- With IP Control paired, power on and off use commands that do not toggle, and a TV in network standby wakes at once.
- A repair notice appears when the TV drops the IP Control pairing.
- Changing the TV address moved under the Reconfigure menu.
- Without IP Control everything works as before.

## 2026.12.5

- Fix: `turn_on` no longer presses the power key while the TV is still waking. A TV that was waking reported standby after the wake packet, the key toggled it, and it switched straight back off (a flash on, then off, then a second wake). The wake packet is now sent, the TV is polled every second for up to 20 seconds, and the power key is pressed once only if the TV is still awake on the network but not on after that wait. The state also turns `on` as soon as the TV reports it.

## 2026.12.4

- Fix: a blank `PowerState` from a TV that is awake on the network but not on (seen on the LH85BEDHLGFXGO commercial display) is now `standby`, not `on`. Before, Home Assistant showed such a TV on and `turn_on` did nothing. A missing `PowerState` still means `on`.

## 2026.12.3

- First stable release. Proven live on two TVs (power, volume, mute, app launch, Input and App on screen sensors, camera display automations). Same code as 2026.12.2-beta, now licensed Apache-2.0 with a NOTICE.

## 2026.12.2-beta

- The input entity option also accepts a media player, whose `source` attribute is read (for example the SmartThings TV), so the Input sensor can show HDMI2.

## 2026.12.1-beta

- New `Input` sensor and media player `source`: the app on screen, or `External input`; an optional input entity in the options names the HDMI port.
- Removed the duplicate mute switch and volume number; the media player already has both.
- New realistic brand icon.

## 2026.12.0-beta

First release.

- Media player, remote, sensors, buttons, volume, mute and aspect ratio entities for Samsung Tizen TVs, over the TV's local API with no cloud.
- Reports the app on screen and the running apps, which the built-in integrations cannot.
- A TV that is off or unreachable reads `off`, the entry always loads, and a 5 second probe notices power changes within seconds.
- Config flow with on-screen pairing, reauth, reconfigure and options for extra apps and the Wake-on-LAN broadcast address.
- Services to send keys, launch and close apps and type text; DLNA casting with seek.
- Vendors its client library so there is no runtime dependency.
