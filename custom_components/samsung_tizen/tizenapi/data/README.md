# App catalog

`apps.json` maps Tizen app ids to names. Every id here was verified against a real
TV (`GET :8001/api/v2/applications/<id>` returned the name shown). The TV answers
404 for an app that is not installed, so a catalog entry costs nothing on a TV
without it. Add more ids in the integration options (`id=Name`, one per line).
