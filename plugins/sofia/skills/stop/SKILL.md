---
name: stop
description: Turns Sofia off and removes her autostart. Use when the user says "/sofia:stop", "останови Софию", "выключи Софию".
---

# Sofia stop

Talk to the user in Russian, short.

1. Run `~/.sofia/app/bin/sofia status` and tell the user if any session is running: stopping Sofia does not stop a build that is already running, but nobody will post its result (Telegram or the web panel) until Sofia is started again.
2. Run `~/.sofia/app/bin/sofia uninstall`.
3. Say that settings and the ticket journal stay in `~/.sofia`, and `/sofia:start` turns her on again.
