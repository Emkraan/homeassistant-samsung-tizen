# Changelog

## 2026.12.0-beta

First release.

- Media player, remote, sensors, buttons, volume, mute and aspect ratio entities for Samsung Tizen TVs, over the TV's local API with no cloud.
- Reports the app on screen and the running apps, which the built-in integrations cannot.
- A TV that is off or unreachable reads `off`, the entry always loads, and a 5 second probe notices power changes within seconds.
- Config flow with on-screen pairing, reauth, reconfigure and options for extra apps and the Wake-on-LAN broadcast address.
- Services to send keys, launch and close apps and type text; DLNA casting with seek.
- Vendors its client library so there is no runtime dependency.
