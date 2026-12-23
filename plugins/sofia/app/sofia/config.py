"""Settings and state of Sofia. Everything lives in one folder: ~/.sofia (or $SOFIA_HOME)."""
import datetime
import json
import os
import tempfile
import time

DEFAULTS = {
    "telegram_token": "",
    "chat_id": None,                 # the Telegram group Sofia writes to
    "allowed_user_ids": [],          # only these people can command Sofia
    "workspace": "~/Documents/Automotivebanner",
    "mode": "auto",                  # auto = Sofia starts new tickets herself; manual = only those you pick
    "max_parallel": 4,               # projects built at the same time
    "poll_minutes": 30,              # how often MRM is checked (the user 2026-12-08: every 30 minutes)
    "mrm_server": "claude_ai_MRM",   # the MRM connector's name inside Claude Code
    "mrm_space": "Design Mockups",
    "mrm_status": "Assigned",
    "mrm_review_status": "Waiting Review",   # where an approved ticket goes, with its demo link
    "mrm_rework_status": "Rework Needed",    # a handed-in ticket the client sent back with revisions
    # The MRM boards Sofia reads, each by the same rules: `new` = to build, `rework` = sent back with
    # revisions, `done` = where an approved ticket goes. The first board's ticket keeps the plain MRM
    # id in Sofia's journal; a ticket on another board is a separate project "<id>@<space>".
    "boards": [
        {"space": "Design Mockups", "new": "Assigned", "rework": "Rework Needed", "done": "Waiting Review",
         "label": ""},
        {"space": "Design Production", "new": "Assigned", "rework": "Sent but needs revision",
         "done": "Ready", "label": "Production"},
    ],
    "claude_bin": "claude",
    "build_model": None,             # None = Claude Code's own default
    "poll_model": "haiku",
    "permission_mode": "auto",
    "chrome": True,
    "run_timeout_minutes": 240,
    "progress_minutes": 10,          # how often a running session reports in its topic
    "telegram_gap_minutes": None,    # report a Telegram outage this long when it ends; None = never
                                     # (a computer that sleeps loses Telegram every time; set it on
                                     # a machine that is on around the clock, e.g. 5)
    "stall_minutes": 20,             # silence after which Sofia warns that a session may be stuck
    "extra_build_args": [],
    "extra_poll_args": [],
    "transcribe_cmd": None,          # e.g. ["my-tool", "{file}"]; None = voice notes are not read
    "api_base": "https://api.telegram.org",
    # where Sofia talks to the user: "telegram" (the bot and its group) or "web" (a page on this computer,
    # http://localhost:<web_port>). None = web on Windows, Telegram elsewhere.
    "channel": None,
    "web_port": 8788,
    # the panel on Vercel (repo folder panel/): the Upstash Redis it shares with Sofia, set by `sofia relay`
    "relay_url": None,
    "relay_token": None,
    "panel_url": None,
    # the MRM Lobby's campaign chat (sofia/lobby.py): MRM's API, and the secret Sofia shows it to collect the
    # writer's own MRM token; set by `sofia lobby`. Uses the same Upstash Redis as the panel (relay_url/token).
    "lobby_api": "https://api.beepath.io",
    "lobby_secret": None,
    "lobby_timeout_minutes": 30,
    # credits (sofia/credits.py), shown at the top right of the Vercel panel
    "credit_usd": 0.15,              # one credit = this much of the API price
    "credit_monthly": 10000,         # the balance of a month (the user 2026-12-18); None = unlimited
    "credit_limits": {},             # {"anna@studio.com": 2000}: that person's own monthly balance
    # clients who may write on their own card through MRM (War Room, 2026-12-19): the MRM `company` of the
    # tickets they may write on. Their messages wait for someone at the studio to press "Apply client message".
    "client_companies": ["Warroom"],
    # designers whose tickets Sofia takes too, besides those of her own MRM login (2026-12-22: she works under the
    # team's account and still for the people named here): their MRM e-mails.
    "also_for": [],
    # their own auto / manual mode, set by their own switch on the Vercel panel: {"anna@studio.com": "manual"}.
    # It is about their tickets only; with none set, their tickets follow `mode`.
    "modes": {},
}


def home():
    return os.path.expanduser(os.environ.get("SOFIA_HOME", "~/.sofia"))


def path(*parts):
    return os.path.join(home(), *parts)


REPLACE_TRIES = 8   # about 1.4 s in all


def write_json(file_path, data, private=False):
    """Atomic write, so a crash never leaves half a file."""
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(file_path), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    if private:
        os.chmod(tmp, 0o600)
    # Windows refuses the swap ("Access is denied") while anything has the file open for a moment: the
    # panel reading it, an antivirus, OneDrive. It is free again a moment later, so try a few times.
    for attempt in range(REPLACE_TRIES):
        try:
            os.replace(tmp, file_path)
            return
        except PermissionError:
            if attempt == REPLACE_TRIES - 1:
                try:
                    os.unlink(tmp)   # no stray .tmp files next to the state
                except OSError:
                    pass
                raise
            time.sleep(0.05 * (attempt + 1))


def read_json(file_path, default):
    try:
        with open(file_path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def load_config():
    cfg = dict(DEFAULTS)
    cfg.update(read_json(path("config.json"), {}))
    cfg["workspace"] = os.path.expanduser(cfg["workspace"])
    return cfg


def channel(cfg):
    return cfg.get("channel") or ("web" if os.name == "nt" else "telegram")


def save_config(cfg):
    stored = {k: v for k, v in cfg.items() if k in DEFAULTS and v != DEFAULTS[k]}
    write_json(path("config.json"), stored, private=True)


EMPTY_STATE = {
    "offset": 0,            # Telegram update offset
    "paused": False,
    "last_poll": 0,
    "first_poll_done": False,
    "tickets": {},          # ticket_id -> record
    "threads": {},          # str(message_thread_id) -> ticket_id
    "messages": {},         # str(message_id) -> ticket_id (for groups without topics)
}


def load_state():
    state = json.loads(json.dumps(EMPTY_STATE))
    state.update(read_json(path("state.json"), {}))
    return state


def save_state(state):
    write_json(path("state.json"), state)


def boards(cfg):
    return cfg.get("boards") or [{"space": cfg["mrm_space"], "new": cfg["mrm_status"],
                                  "rework": cfg["mrm_rework_status"], "done": cfg["mrm_review_status"],
                                  "label": ""}]


def also_for(cfg):
    """The designers in `also_for`, as MRM's e-mails are kept in the tickets (lower case)."""
    return {str(e).strip().lower() for e in cfg.get("also_for") or [] if str(e).strip()}


def own_mode(cfg, email):
    """The mode this person set for their own tickets, or None: their tickets follow the general one."""
    email = (email or "").strip().lower()
    return (cfg.get("modes") or {}).get(email) if email in also_for(cfg) else None


def mode_of(cfg, ticket=None):
    """"auto" or "manual" for this ticket: its owner's own mode, else the general one."""
    return own_mode(cfg, (ticket or {}).get("owner_email")) or cfg.get("mode") or "auto"


def board_of(cfg, ticket):
    """The board a ticket record belongs to (records from before boards existed: the first one)."""
    all_boards = boards(cfg)
    space = (ticket or {}).get("space")
    return next((b for b in all_boards if b["space"] == space), all_boards[0])


def when(stamp):
    """MRM's time ("2026-12-23T01:02:25.166375+00:00") as seconds, or None."""
    try:
        at = datetime.datetime.fromisoformat(str(stamp).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return (at if at.tzinfo else at.replace(tzinfo=datetime.timezone.utc)).timestamp()


def mrm_id(ticket):
    return ticket.get("mrm_id") or ticket["id"].split("@")[0]
