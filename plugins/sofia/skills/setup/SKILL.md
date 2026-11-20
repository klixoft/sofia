---
name: setup
description: One-time setup of Sofia on this computer — connects the Telegram bot and group and checks that Claude Code, banner-kit and the MRM / Flow connectors are ready. Use when the user says "/sofia:setup", "настрой Софию", "подключи бота", or after installing the sofia plugin.
---

# Sofia setup

Talk to the user in Russian, short. Never ask them to paste the bot token into the chat.

1. If `~/.sofia/app/bin/sofia` is missing, run `sh "${CLAUDE_PLUGIN_ROOT}/hooks/session_start.sh"` once.
2. Tell the user what to prepare in Telegram, as a short numbered list:
   - create a bot at @BotFather (`/newbot`); in `/mybots` → Bot Settings: **Allow Groups** on, **Group Privacy** off;
   - create a group, turn on **Topics**, add the bot as **administrator** with "Manage topics";
   - copy the bot token so it stays on the clipboard.
3. When they say the token is copied, run `~/.sofia/app/bin/sofia setup --clipboard` — in the user's Terminal panel when a terminal tool exists (they can watch it), else with Bash and a 10-minute timeout. It reads the token from the clipboard, then waits up to 10 minutes for any message in the group: ask the user to write one there now.
4. Run `~/.sofia/app/bin/sofia doctor` and show its lines as they are. For a ❌ give the one fix it names (e.g. `claude auth login` in a terminal — the terminal Claude Code has its own sign-in, separate from the app; the MRM and Flow connectors belong to the Claude account that is signed in there).
5. When everything is ✅, say that `/sofia:start` turns Sofia on.
