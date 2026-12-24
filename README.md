# Sofia

A dispatcher of banner projects. She takes tickets from MRM, starts a background Claude Code session for each one with
`/banner-kit:banner-brief`, sends you the link to the campaign in Flow (in Telegram or a web panel), passes your
revisions back to the same session, and hands the finished project in to MRM.

Sofia herself does not build banners or change banner-kit: the Claude Code sessions she starts do all the work in Flow
and MRM.

## What the computer needs

- Claude Code, signed in from the terminal: `claude auth login`
  (the terminal has its own sign-in, separate from the app; the MRM and Flow connectors come from that account)
- the banner-kit plugin and its workspace
- Python 3 (Macs usually have it). No third-party libraries.

## Install

```
claude plugin marketplace add klixoft/sofia
claude plugin install sofia@sofia-marketplace
```

Restart Claude Code, then:

- `/sofia:setup`: connect the Telegram bot and group, and check that everything is ready
- `/sofia:start`: turn Sofia on (now and at every login)
- `/sofia:status`: what is in progress
- `/sofia:stop`: turn Sofia off

To update: `claude plugin marketplace update sofia-marketplace && claude plugin update sofia@sofia-marketplace`,
restart Claude Code, then run `~/.sofia/app/bin/sofia restart`. Builds in progress are not interrupted.

## Windows, and the web panel instead of Telegram

On Windows Sofia talks to you through a page in the browser instead of Telegram: **http://localhost:8788** (it opens only
on this computer; there is a “Sofia” shortcut on the desktop). It does what the bot does: pause and resume, auto or
manual mode, the coordinator's model, an MRM check, the list of projects with their statuses and brief marks, the
buttons to take, approve, apply revisions, handle a ticket yourself or start from scratch, and a feed for each project
where you write revisions and answers and attach files.

You need Python 3 from python.org (tick “Add python.exe to PATH”), Git for Windows (Git Bash), Claude Code signed in
(`claude auth login`), and the banner-kit and sofia plugins. Then, in Claude Code on that computer:

- `/sofia:setup` picks the web panel by itself (or in Git Bash: `~/.sofia/app/bin/sofia setup --web [banner folder]`)
- `/sofia:start` starts Sofia now and at every Windows login (a shortcut in the Startup folder)

Commands (Git Bash): `~/.sofia/app/bin/sofia open` opens the panel, `… restart` restarts Sofia after an update,
`… uninstall` stops her and turns off start at login. For another port: `sofia setup --web --port=8789`.
The panel also works on a Mac (`sofia setup --web`); without that, a Mac uses Telegram.

**One Sofia for all computers.** Before you turn her on somewhere else, turn her off here (`/sofia:stop`), or both will
take the same tickets.

## The team's panel on Vercel

The same projects on a website the team can open from anywhere, with sign-in. Sofia keeps running on her own computer
and shares one Upstash Redis with the site. How to deploy and connect it: [panel/README.md](panel/README.md).

**Whose tickets to show** is picked at the top: everyone, your own, or one designer. Once a day Sofia asks MRM who the
designers are: whoever had at least 10 tickets on `Design Mockups` in the last 180 days. It is a view, not a permission:
everyone who can sign in can pick anyone. Other designers' tickets are there
only to be looked at, except those of the people Sofia also works for (next paragraph).

**Working for more people.** Sofia takes the tickets of the MRM account she is signed in with, and those of the designers
in `also_for` in `config.json` (their MRM e-mails: `"also_for": ["anna@studio.com"]`, then `sofia restart`). Their tickets
stay theirs in MRM. To hand them in, her MRM account needs MRM's “Work on any ticket” right. Each of them has their own Auto / Manual
switch: signed in to the panel, it changes only their tickets (kept in `modes`); until they press it, their tickets
follow the general mode. Everyone else's switch, the local panel and Telegram set the general mode.

**Credits** at the top right of that panel show what the campaigns cost: one credit is $0.15 of the Claude API price
(`credit_usd`). The counter goes down: it shows what is left of the month's balance (`credit_monthly`, 10,000), and starts again on the
1st. `credit_limits` gives a person their own monthly balance; `credit_monthly` null = unlimited, the counter then shows
what was used. The Done column lists the newest project first.

## How she works

**Which tickets.** Every 30 minutes she asks MRM for your tickets on two boards (`boards` in `config.json`):

| Board | Build | Revisions | When handed in |
|---|---|---|---|
| `Design Mockups` | `Assigned` | `Rework Needed` | `Waiting Review` |
| `Design Production` | `Assigned` | `Sent but needs revision` | `Ready` |

- The tickets of the designers in `also_for` count as hers too.
- A ticket is yours when you are its designer on the board, or when the board has no designer and the ticket is
  assigned to you.
- The same ticket in Production is a separate project (“… · Production”). If the ticket already has a Flow demo link
  and the client does not ask for a new campaign, that campaign is updated; otherwise a new one is built.
- The very first time she starts nothing: she sends the list with buttons to take tickets.
- A ticket that is missing from your MRM list in two checks in a row (for example, you moved it yourself) is closed in
  Sofia's own journal only, with a message about it. If it comes back, she carries on.

**Tickets marked `[ad audit]`.** The mark in the ticket's brief (any case; the title counts too) means the client sent
their own ad and wants it improved. Before the first build of a ticket Sofia has its brief read once (about 15 seconds):
the client's text, the AI brief and the linked Google Docs that MRM can read. The answer is kept for the ticket's
revisions; `/restart` reads the brief again. Sofia gives such a ticket, and all its revisions, to the `ad-enhancer` plugin (`/ad-enhancer:ad-audit`), and
nothing else is made for it. The client's ad must be in the ticket (an attachment or a link); without it the ticket is
marked failed (in manual mode: a question) with the file that is needed. On a computer without that plugin the ticket does not start, and Sofia says how to install
it. Every ticket without the mark goes to banner-kit as before.

**Auto and manual mode** (`/mode`, or `/auto` and `/manual`):

| | 🤖 Auto (default) | ✋ Manual |
|---|---|---|
| New tickets | Takes proactive ones at once; RFPs and tickets with no type once they are brief ready | Sends them with a button and starts what you pick |
| Revisions from MRM | Starts them herself | Sends them with a button |
| A question from the agent | Not asked: it decides by the brief, publishes the campaign as it is and lists the open points | Sends it and waits for your answer |
| A finished project | Hands it in to MRM herself | Waits for you to press “Approve”, then hands it in |

In auto mode a project stops only when there is nothing to publish or no way to publish it (no brief, a lost connector,
an agency with no company in Flow): then it is marked failed, with the reason. Switching to auto mode also moves on the
projects that were waiting for your answer.

**How many at once.** What she starts herself is limited to 4 projects at a time (`max_parallel`), by priority, then by
due date. What you start (a button, `/restart`, a message in a project's topic) starts at once, with no limit.

**Topics.** Each project has its own topic in the Telegram group: progress every 10 minutes, a warning when the session
has been silent for 20 minutes, the agent's questions (manual mode), and the result with the Flow link. Text, photos and files you
send there go to the same session. If you write in the group itself, she asks which ticket the message is for.

**Handing in.** She adds the Flow link to the ticket's Deliverables and changes the status. After revisions to the same
campaign she changes only the status, as the link is already there. If MRM does not let her change the status (you are
not the ticket's designer on that board), she asks you to set it yourself.

**Revisions to a delivered ticket.** Write them, or attach a PDF, in the project's topic: Sofia continues the same
session and updates the same campaign. When MRM sends a ticket back, the session reads both the client's comments in the
ticket's showcase (`https://mrm.sofiapulse.com/p/<slug>`) and the current brief. This also works for a ticket Sofia did
not build: the campaign link comes from the showcase, and she asks for it only if it is not there. To see the comments
yourself: `~/.sofia/app/bin/sofia showcase <slug|url> [--since ISO]`.

**When something goes wrong.**

- Sessions that fail right after starting pause the queue, and she says why.
- A session stopped by the time limit (240 minutes) reports how far it got and whether there is a link. Write
  “continue” and it goes on from there.
- When the Claude usage limit is reached, she pauses. Send `/ready` once it is lifted and she resumes what was stopped.

## Commands

In Telegram (the web panel has buttons for the main ones):

| Command | What it does |
|---|---|
| `/status` | What is in progress |
| `/list` | Checks MRM and shows the work and the tickets not started yet |
| `/poll` | Checks MRM now |
| `/pause` | Finishes what is started and still applies your revisions, but starts no new tickets or revisions from MRM |
| `/ready` (or `/resume`) | Goes on after a pause or the usage limit |
| `/restart` | Builds a ticket from scratch (in its topic, or pick it from the list) |
| `/mode`, `/auto`, `/manual` | Auto or manual mode |
| `/model` | The coordinator's model |
| `/byhand` | In a ticket's topic: you handle it yourself |
| `/keys` | Shows the control buttons |

**`/byhand`** (or the “I'll handle it” button): Sofia leaves the ticket alone, takes no revisions for it from MRM and does
not hand it in. `/list` shows it under “You handle them”. Write in its topic and it is hers again.

**`/model`**: Fable, Opus, Sonnet, or Claude Code's default (the model in `~/.claude/settings.json`); `/model opus` sets
it at once. It applies from the next run. The agents inside a build (researcher, builders, art director, QA, publisher)
use the models set in banner-kit. When the limit of one model runs out, Sofia offers the others: pick one and send
`/ready`.

## MRM Lobby v2: campaign chat (staff test)

In MRM's **Lobby v2** (`mrm.sofiapulse.com/lobby-v2`), a Sofia staff member opens a campaign and writes in **Chat with
Sofia**. Sofia, on this computer, answers in one Claude Code session per campaign and person (`sofia/lobby.py`).

- **She acts in MRM as the person writing.** For each message she collects that person's 1-hour MRM token from MRM
  (`POST /api/sofia/lobby-grant`, with the shared secret) and gives it to the session in its own MCP config
  (`mrm` server, deleted after the run). This computer's MRM connector (`mrm_server`) is switched off in those
  sessions, so MRM checks every call against that person's own permissions. The token never passes through Redis.
- **No shell or file writing** in these sessions (Bash, Write, Edit, NotebookEdit are off): the messages come from the web.
- Uses the same Upstash Redis as the Vercel panel (keys `sofia:lobby:*`), and works with Telegram or the web panel.

Turn it on (once): connect the Redis (`sofia relay <.env file>`), put MRM's `SOFIA_LOBBY_SECRET` in a file, then

```
~/.sofia/app/bin/sofia lobby <file with the secret> [https://api.beepath.io]
~/.sofia/app/bin/sofia restart
```

then delete the file. `sofia lobby off` turns it off. Settings: `lobby_api`, `lobby_timeout_minutes` (30).

## War Room: MRM's doorbell and clients on their own card (0.1.69)

War Room requests are MRM tickets assigned to this account; Sofia builds them like any other. Two things come
through the same Redis list as the panel's actions (`sofia:actions`):

- **Doorbell** `{"kind": "ring", "ticket", "event", ...}`: new or changed work. Sofia runs her usual MRM check
  soon instead of at the next `poll_minutes`, at most once a minute (rings close together share one check). A ring
  only makes her read MRM; any `kind` she does not know is skipped.
- **A client's message** `{"kind": "send", "client": true, "by", "org", "ticket", "thread", "text"}`:
  - only on a card whose MRM `company` is in `client_companies` (default `["Warroom"]`), named by `ticket`
    (and its own `thread`, when given). Otherwise it is dropped and logged.
  - never a command (`/pause` stays words), no files; a client's `command` or `press` is refused.
  - it waits on the card: nothing runs until someone at the studio presses **Apply client message** (`ca:`).
  - the run that takes it in gets **no MRM tools** (`--disallowedTools mcp__<mrm_server>`), and the client's
    words reach the session quoted, as feedback on that campaign only. The hand-in stays Sofia's own step.
  - the client reads only "Got it. We’re updating this campaign and will post here when it’s ready."; MRM hides
    the Apply button inside that message from them.
- **A client's Rework Needed** (MRM's "Request changes": a comment plus Rework Needed, on a War Room card): Sofia
  takes it the normal way, but that run also gets no MRM tools. It reads the client's comments from the showcase's
  public page (`sofia showcase`), quoted as data.

The MRM check also keeps each ticket's `company`, `made_by` and `kind` (stored as `mrm_kind`).

The showcase's public API is read at `mrm-api.sofiapulse.com` (was `api.beepath.io`). The Lobby chat's
`lobby_api` still says `api.beepath.io`: `/api/sofia/lobby-grant` never shipped on either name.

## Limitations

- **One computer.** The journal of taken tickets is local, and a Telegram bot delivers messages to one receiver only: two
  Sofias would build the same ticket twice.
- **Voice messages are not transcribed** unless you set your own command (`transcribe_cmd`).
- **Do not publish banner-kit while builds are running:** the sessions read the kit as they work.

## Where things are

| Path | What |
|---|---|
| `~/.sofia/app/` | a copy of the program from the plugin, replaced by every update |
| `~/.sofia/config.json` | settings (the bot token is here; only your user can read the file) |
| `~/.sofia/state.json` | the journal of tickets |
| `~/.sofia/runs/<ticket>/` | the sessions' answers |
| `~/.sofia/logs/sofia.log` | Sofia's own log |
| `~/.sofia/web.json` | the web panel's messages |

Settings in `config.json`, all optional (defaults in brackets):

- **Work:** `mode` (auto), `max_parallel` (4), `poll_minutes` (30), `boards`, `build_model`, `permission_mode` (auto)
- **Reports and limits, in minutes:** `progress_minutes` (10), `stall_minutes` (20), `run_timeout_minutes` (240)
- **Connection:** `channel` (`web` on Windows, `telegram` elsewhere), `web_port` (8788), `mrm_server`, `transcribe_cmd`
- **Credits:** `credit_usd` (0.15, the price of one credit), `credit_monthly` (10000 a month; null = unlimited),
  `credit_limits` (`{"email": credits}`, a person's own monthly balance)

All of them, with comments: `plugins/sofia/app/sofia/config.py`.

## Development

The code is in `plugins/sofia/app`, the Vercel panel in `panel`. Run the tests before publishing:

```
cd plugins/sofia/app && python3 -m unittest discover -s tests
```

They run the full cycle against a fake Telegram and a fake Claude Code. Then raise `version` in
`plugins/sofia/.claude-plugin/plugin.json`. A push to `main` also deploys the Vercel panel.
