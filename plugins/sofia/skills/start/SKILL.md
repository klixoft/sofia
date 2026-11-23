---
name: start
description: Turns Sofia on: she starts now and at every login, polls MRM every hour and builds tickets in the background. Use when the user says "/sofia:start", "запусти Софию", "включи Софию".
---

# Sofia start

Talk to the user in Russian, short.

1. Run `~/.sofia/app/bin/sofia doctor`. If anything is ❌, show it and stop — offer `/sofia:setup`.
2. Run `~/.sofia/app/bin/sofia install` (macOS: starts Sofia now and at every login). On another system say that autostart is not available yet and start `~/.sofia/app/bin/sofia run` in the user's terminal instead.
3. Tell the user, in three lines: Sofia is on; the first MRM check sends the list of existing tickets with buttons to the Telegram group, later tickets start by themselves (proactive at once, RFP once it has "brief ready"); bot commands are /status, /list, /restart (build a taken ticket again from scratch), /pause, /ready (go on after a pause or after the usage limit was renewed), /poll, /mode (automatic or manual: in manual Sofia only offers new tickets and Rework Needed with a button).
