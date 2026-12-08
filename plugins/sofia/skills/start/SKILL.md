---
name: start
description: Turns Sofia on: she starts now and at every login, polls MRM every 30 minutes and builds tickets in the background. Use when the user says "/sofia:start", "запусти Софию", "включи Софию".
---

# Sofia start

Talk to the user in Russian, short.

1. Run `~/.sofia/app/bin/sofia doctor`. If anything is ❌, show it and stop — offer `/sofia:setup`.
2. Run `~/.sofia/app/bin/sofia install` (macOS and Windows: starts Sofia now and at every login; Windows: a shortcut in
   the Startup folder and a «Sofia» link on the desktop). On another system say that autostart is not available yet and
   start `~/.sofia/app/bin/sofia run` in the user's terminal instead.
3. Web panel (Windows, or `channel` = web): tell the user to open http://localhost:8788 (or `~/.sofia/app/bin/sofia open`):
   pause / resume, auto / manual mode, the coordinator model, «Check MRM now», the projects with their status and brief
   mark, a feed per project for revisions and answers. Then stop here.
4. Telegram: tell the user, in three lines: Sofia is on; the first MRM check sends the list of existing tickets with buttons to the Telegram group, later tickets start by themselves (proactive at once, RFP once it has "brief ready"); bot commands are /status, /list, /restart (build a taken ticket again from scratch), /pause, /ready (go on after a pause or after the usage limit was renewed), /poll, /mode (automatic or manual: in manual Sofia only offers new tickets and Rework Needed with a button).
