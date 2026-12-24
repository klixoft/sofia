"""Starts Claude Code in the background and reads what it answered."""
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time

from .config import board_of, boards, mode_of, mrm_id

WINDOWS = sys.platform == "win32"

KIT_DECIDES = "- How to build, what to build, which Flow tools: banner-kit decides (references/mrm-ticket.md).\n"

# Added to every build session. It changes nothing in banner-kit: it only tells the
# session how to talk to a person who is not at the computer.
PROTOCOL = """You are run by Sofia, an unattended dispatcher. Nobody is at this computer.
The user reads ONLY your final message of each turn, in Sofia's chat (Telegram or her web panel), and answers there.
- Never use AskUserQuestion or wait for a click. If you truly cannot continue without the user,
  end the turn with the question in your final message.
""" + KIT_DECIDES + """- Final message: ENGLISH ONLY, always (a hard rule): whatever language the user writes in, and even where
  banner-kit or any other skill says to talk to the user in Russian. Every question, report and status
  line Sofia shows is in English. Plain text, short, no markdown tables. List stand-ins and open gaps.
- Your turn ends ONLY when the work is finished or you truly need the user. While a subagent or a
  background task is still running, do not write a final message ("waiting for the publisher…"): wait
  for it in the same turn. Sofia reads the end of a turn as the end of your work.
- The link you give is the campaign's PREVIEW (demo) page that only shows the banners:
  get_campaign -> demoLink, https://flow.sofiapulse.com/demo/<company>/campaign/<id>. Never the
  editor address (/campaigns-v2/<id>, it opens the campaign for editing), never an /api/ address.
- done = you built or changed the campaign in this turn, OR it is the campaign you built for this ticket
  earlier and it needs no change now (the user approved it as it is, his answer changes nothing): give
  its link — Sofia shows it with the approve button and hands it in. `manual` ONLY when the user says he
  handles the ticket himself (by hand, outside Sofia), or the campaign is not one you built for this
  ticket and you changed NOTHING in Flow; then give no link: Sofia must not hand in to MRM, as her own
  delivery, a campaign she did not build or change.
- The very last lines of every final message must be exactly:
SOFIA_STATUS: done | question | failed | manual
SOFIA_LINK: <the campaign's PREVIEW link, when one exists>"""

# Added after PROTOCOL in auto mode only (the user 2026-12-17: tickets hung in auto mode on questions; «она должна
# сразу выкладывать компанию … если менеджер или клиент захотят поправить - они попросят правки»). Manual mode asks.
AUTO = """AUTO MODE is on (SOFIA_MODE=auto): nobody will answer a question, so never end a turn with one. This
replaces every place above, in banner-kit or in a skill that says to ask, to wait for the user or to end with
SOFIA_STATUS: question. It lifts only the waiting, no other rule.
- Build by the brief. Unclear, contradictory or missing in it: decide yourself, the reading closest to the brief.
- Something the brief asks cannot be made as written (a Flow limit, a kit rule, a picture or a feed you cannot get):
  try the real ways first, then make the closest thing that works, or leave that one thing out. Never invent facts
  (prices, dates, addresses, claims): leave them out.
- Publish the campaign to Flow and end with SOFIA_STATUS: done and its link. In the final message list under "Open
  points" what you decided, replaced or left out, as statements, not questions. The manager or the client asks for
  revisions if they want something else.
- SOFIA_STATUS: failed, naming the reason in one line, ONLY when there is nothing to publish or no way to publish it:
  no brief or no revisions to be found anywhere, no campaign to apply revisions to, a connector that stays lost after
  retries, an agency that has no company in Flow."""

POLL_SCHEMA = {
    "type": "object",
    "properties": {"tickets": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "ticket_id": {"type": "string"}, "title": {"type": "string"},
            "priority": {"type": "string"}, "due_date": {"type": ["string", "null"]},
            "reason": {"type": ["string", "null"]}, "am_brief_ready": {"type": "boolean"},
            "mrm_status": {"type": "string"}, "space": {"type": "string"},
            "assigned_to_id": {"type": ["string", "null"]}, "designer_id": {"type": ["string", "null"]},
            "designer_email": {"type": ["string", "null"]}, "assigned_to_email": {"type": ["string", "null"]},
            "showcase_slug": {"type": ["string", "null"]},
            "company": {"type": ["string", "null"]}, "made_by": {"type": ["string", "null"]},
            "kind": {"type": ["string", "null"]}, "created_at": {"type": ["string", "null"]}},
        "required": ["ticket_id", "title", "assigned_to_id", "designer_id"]}},
        "me": {"type": "string"}},
    "required": ["tickets", "me"],
}


def poll_prompt(cfg, known=()):
    """known: MRM ticket ids whose showcase Sofia already has (not asked again)"""
    calls = []
    for b in boards(cfg):
        for status in (b["new"], b["rework"]):
            calls.append("space='%s', status='%s', limit=100" % (b["space"], status))
    rework = ", ".join(sorted({"'%s'" % b["rework"] for b in boards(cfg)}))
    showcase = (
        "\n3. A ticket back with revisions has a showcase. For every ticket listed by a call with the status "
        "%s%s, call mcp__%s__presentation_summary with its ticket_id and return that answer's `slug` in "
        "`showcase_slug`; null for every other ticket, and null when the answer has no slug or the call "
        "fails (never retry it, never drop the ticket for it)."
        % (rework, (" (except these ids, already known: %s)" % ", ".join(sorted(known))) if known else "",
           cfg["mrm_server"]))
    return (
        "1. Call mcp__%(server)s__whoami (load the tools with ToolSearch if they are deferred) and "
        "return your own user id in `me`.\n"
        "2. Call mcp__%(server)s__list_tickets %(n)d times, once with each of these (no `designer` "
        "argument):\n%(calls)s\n"
        "Return every ticket of every answer exactly as the tool gives it, nothing invented and "
        "nothing filtered out: ticket_id, title, priority, due_date, reason, am_brief_ready, "
        "`assigned_to_id` (the ticket's own field), `designer_id` (the user_id of the row's "
        "`space.designer`, null when that is null), `designer_email` (that designer's `email`), "
        "`assigned_to_email` (the email of the row's `assigned_to`, null when none), and `space` and "
        "`mrm_status` = the space and status of the call that listed it, and the row's `company`, `made_by`, "
        "`kind` and `created_at` as the tool gives them (null when a row has none). A ticket listed by two calls is returned twice.%(showcase)s\n"
        "Call no other tools and change nothing."
        % {"server": cfg["mrm_server"], "n": len(calls), "calls": "\n".join("- " + c for c in calls),
           "showcase": showcase})


def owner(row):
    """Whose ticket it is, by the same rule as mine(): (user_id, email), or None when nobody has it."""
    who = "designer" if row.get("designer_id") else "assigned_to"
    uid = row.get(who + "_id")
    return (uid, (row.get(who + "_email") or "").strip().lower()) if uid else None


def mine(row, me):
    """A ticket is the user's on a board when he is its designer there, or when the board has no
    designer for it and the ticket itself is assigned to him (Design Production cards, 2026-11-23)."""
    designer = row.get("designer_id")
    return designer == me if designer else row.get("assigned_to_id") == me


KIT_FILE = "~/.banner-kit/skills/banner-brief/references/mrm-ticket.md"

# A ticket with the mark [ad audit] in its BRIEF (the user 2026-12-24; its title counts too): the client sent their own ad
# and it is improved by another plugin, ad-enhancer. Such a ticket never reaches banner-kit, and every other ticket never
# reaches ad-enhancer. Sofia has the brief read once before the first build (mark_cmd) and the answer stays on the ticket.
AD_MARK = re.compile(r"\[[\s\\]*ad[\s_-]*audit[\s\\]*\]", re.I)   # \\ : an AI brief is markdown, "\\[ad audit\\]"
AD_SKILL = "/ad-enhancer:ad-audit"
AD_DECIDES = (
    "- How to build, what to build, which Flow tools: the skill " + AD_SKILL + " decides. This ticket is marked "
    "[ad audit]: ONLY that service. banner-kit is not used and no other banners are made.\n"
    "- No ad of the client in the ticket, or a file that skill cannot take: make nothing instead of it. End with "
    "SOFIA_STATUS: failed in auto mode, question in manual mode, and name the file that is needed.\n")
AD_UNREAD = (
    "- Sofia could not read this ticket's brief before starting you. If the brief has the mark [ad audit], do not go on "
    "with banner-kit and make no ordinary banners: work by the skill " + AD_SKILL + " only.\n")
AD_MISSING = (
    "This ticket is marked [ad audit], and the ad-enhancer plugin is not installed on this computer, so I did not start "
    "it. Install it: claude plugin marketplace add ppavlushka/ad-enhancer, then claude plugin install "
    "ad-enhancer@ad-enhancer-marketplace, then its setup. After that send /restart here for a new ticket, or your "
    "revisions again.")


def ad_audit(ticket):
    if ticket.get("ad_audit") is not None:   # decided from the brief before the first build
        return ticket["ad_audit"]
    return bool(AD_MARK.search(ticket.get("title") or ""))


def mark_cmd(cfg, ticket):
    """One read-only run that only fetches the brief. The mark is looked for by brief_mark() in MRM's own answer, not by
    the model."""
    tool = "mcp__%s__get_brief" % cfg["mrm_server"]
    cmd = [cfg["claude_bin"], "-p",
           "Call %s once with ticket_id='%s' (load it with ToolSearch if it is deferred). Then answer with the one "
           "word: done. Call no other tools and change nothing." % (tool, mrm_id(ticket)),
           "--output-format", "json", "--verbose",   # verbose: the tool's answer is in the output too
           "--permission-mode", cfg["permission_mode"], "--permission-prompts", "none",
           # the session is kept: a long brief is saved in its folder, and an unkept one deletes it before we read it
           "--allowedTools", tool]
    if cfg.get("poll_model"):
        cmd += ["--model", cfg["poll_model"]]
    return cmd + list(cfg.get("extra_poll_args") or [])


def brief_mark(out_path):
    """mark_cmd's output -> True / False: the brief (the client's text, the AI brief, the linked Google Docs) has the
    mark or not. None: the brief was not read."""
    try:
        with open(out_path, encoding="utf-8", errors="replace") as f:
            messages = json.load(f)
    except (OSError, ValueError):
        return None
    for message in messages if isinstance(messages, list) else []:
        content = (message.get("message") or {}).get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict) or block.get("type") != "tool_result":
                continue
            answer = block.get("content")
            text = answer if isinstance(answer, str) else "".join(
                a.get("text") or "" for a in answer or [] if isinstance(a, dict))
            saved = re.search(r"saved to (.+?\.(?:txt|json))", text) if "exceeds maximum" in text[:300] else None
            if saved:   # a long answer is kept in a file, only its path is in the output
                try:
                    with open(saved.group(1), encoding="utf-8", errors="replace") as f:
                        text = f.read()
                except OSError:
                    return None
            if '"source_brief"' in text:
                return bool(AD_MARK.search(text))
    return None


def ad_enhancer_installed():
    base = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude"))
    try:
        with open(os.path.join(base, "plugins", "installed_plugins.json"), encoding="utf-8") as f:
            return any(name.startswith("ad-enhancer@") for name in json.load(f).get("plugins") or {})
    except (OSError, ValueError, AttributeError):
        return False


# Sofia is only the secretary (the user 2026-11-30): she passes the ticket's facts and the user's words; HOW to build,
# which route, templates and Flow tools is banner-kit's decision (KIT_FILE), never written here.
REVISION_NOTE = (
    "A message from the user about the campaign you already delivered for this ticket%(link)s. "
    "Work by %(how)s.")


def project_slug(ticket, cfg):
    """The ticket's OWN project folder in the workspace (2026-11-23: two MRM tickets titled «McDonalds - Equativ - Nov 2026»
    were built in ONE folder and mixed): flow-components/<slug>-brief/ticket.txt holds its id (banner-kit `brief.sh new
    --ticket`), else the one folder whose flow-campaign.json holds the ticket's campaign (its link). None = not found."""
    fc = os.path.join(cfg.get("workspace") or "", "flow-components")
    try:
        names = [n for n in os.listdir(fc) if n.endswith("-brief")]
    except OSError:
        return None
    # rounds are forks (banner-kit `brief.sh fork`): several folders may hold the ticket / its campaign — the LATEST one
    # (its flow-campaign.json / ticket.txt written last) is the one the next round copies
    def latest(hits):
        return max(hits, key=lambda h: h[0])[1] if hits else None

    m = re.search(r"/campaign/([0-9a-f-]{36})", ticket.get("link") or "")
    by_camp, by_ticket = [], []
    for n in names:
        p = os.path.join(fc, n, "flow-campaign.json")
        try:
            with open(p) as fh:
                if m and m.group(1) in (json.load(fh).get("campaigns") or []):
                    by_camp.append((os.path.getmtime(p), n[:-6]))
        except (OSError, ValueError, AttributeError):
            pass
        p = os.path.join(fc, n, "ticket.txt")
        try:
            with open(p) as fh:
                if fh.read().strip() == ticket.get("id"):
                    by_ticket.append((os.path.getmtime(p), n[:-6]))
        except OSError:
            pass
    return latest(by_camp) or latest(by_ticket)


def project_note(ticket, cfg):
    """A fact Sofia knows, not an instruction: the folder the ticket's last round was built in."""
    slug = project_slug(ticket, cfg)
    return ("The ticket's latest project folder: flow-components/%s-brief.\n" % slug) if slug else ""


def revision_note(ticket):
    how = AD_SKILL + " § A revision" if ad_audit(ticket) else KIT_FILE + " § A message from the user after delivery"
    return REVISION_NOTE % {"how": how, "link": (" (" + ticket["link"] + ")") if ticket.get("link") else ""}


def ticket_line(ticket, cfg):
    b = board_of(cfg, ticket)
    facts = ["ticket_id %s" % mrm_id(ticket), "priority %s" % (ticket.get("priority") or "-"),
             "due %s" % (ticket.get("due_date") or "-"), "MRM space %s" % b["space"]]
    if ticket.get("reason"):
        facts.append("reason %s" % ticket["reason"])
    if b is not boards(cfg)[0]:
        facts.append("a later stage, label \"%s\"" % (b.get("label") or b["space"]))
    return "MRM ticket \"%s\" (%s)" % (ticket["title"], ", ".join(facts))


def rework_prompt(ticket, cfg, fresh_session):
    """The ticket came back with revisions (Rework Needed / Sent but needs revision)."""
    ad = ad_audit(ticket)
    text = ("%(ticket)s is back in %(status)s: the client sent revisions to the delivered campaign%(link)s.\n"
            "%(project)sWork by %(how)s."
            % {"ticket": ticket_line(ticket, cfg), "status": board_of(cfg, ticket)["rework"],
               "project": "" if ad else project_note(ticket, cfg),   # ad-enhancer keeps and finds its own projects
               "how": AD_SKILL + " § A revision" if ad else KIT_FILE + " § Revisions",
               "link": (" " + ticket["link"]) if ticket.get("link") else ""})
    if fresh_session:
        text = ("%s Revisions for an existing project (this is not a new "
                "build).\n" % (AD_SKILL if ad else "/banner-kit:banner-brief") + text)
    return text


def build_prompt(ticket, cfg):
    if ad_audit(ticket):
        return ("%s %s.\nThe client's own ad is in this ticket. Improve it and put it into Flow: work by the skill's "
                "§ A ticket." % (AD_SKILL, ticket_line(ticket, cfg)))
    return ("/banner-kit:banner-brief %s.\nBuild it and put it into Flow — work by %s."
            % (ticket_line(ticket, cfg), KIT_FILE))


HANDIN_SCHEMA = {
    "type": "object",
    "properties": {"link_added": {"type": "boolean"}, "status_set": {"type": "boolean"},
                   "detail": {"type": "string"}, "showcase_slug": {"type": ["string", "null"]}},
    "required": ["link_added", "status_set"],
}


def status_only(ticket):
    """Revisions to the SAME campaign: its link is already on the ticket in MRM (handed in before,
    or the showcase's demo link) — only the status changes, the link is never added again."""
    if "status_only" in ticket:   # fixed at the approval, which ends the revision
        return ticket["status_only"]
    return bool(ticket.get("revision")) and ticket.get("link_in_mrm") in (None, ticket.get("link"))


def handin_prompt(ticket, cfg):
    args = {"id": mrm_id(ticket), "link": ticket["link"], "server": cfg["mrm_server"],
            "status": board_of(cfg, ticket)["done"], "space": board_of(cfg, ticket)["space"]}
    # the showcase's address for the panel's "Open Showcase": read-only, and never a reason to fail the hand-in
    args["showcase"] = (
        "Last, whatever the calls above answered, call mcp__%(server)s__presentation_summary with "
        "ticket_id='%(id)s' once and report its `slug` in `showcase_slug` (null when there is none or the "
        "call fails; it changes nothing in link_added and status_set).\n" % args)
    if status_only(ticket):
        return (
            "The approved MRM ticket %(id)s had revisions to the SAME campaign: its demo link is "
            "already on the ticket. Do NOT add or change any link. Load the tool with ToolSearch if it "
            "is deferred and call it once: mcp__%(server)s__set_status with ticket_id='%(id)s', "
            "status='%(status)s', space='%(space)s'.\n%(showcase)s"
            "Call no other tools. Report link_added = true (nothing to add) and status_set as the tool "
            "answered, and in `detail` the tool's own words for anything refused or missing." % args)
    return (
        "Hand in the approved MRM ticket %(id)s. Load the two tools with ToolSearch if they are "
        "deferred and call them in this order, each once:\n"
        "1. mcp__%(server)s__add_demo_link with ticket_id='%(id)s', url='%(link)s'.\n"
        "2. Only when step 1 succeeded (a link that is already there counts as success): "
        "mcp__%(server)s__set_status with ticket_id='%(id)s', status='%(status)s', "
        "space='%(space)s'.\n%(showcase)s"
        "Call no other tools. Report link_added and status_set as the tools answered, and in "
        "`detail` the tool's own words for anything refused or missing (e.g. a checklist)." % args)


def handin_cmd(cfg, ticket):
    tools = ["mcp__%s__set_status" % cfg["mrm_server"], "mcp__%s__presentation_summary" % cfg["mrm_server"]]
    if not status_only(ticket):
        tools.insert(0, "mcp__%s__add_demo_link" % cfg["mrm_server"])
    cmd = [cfg["claude_bin"], "-p", handin_prompt(ticket, cfg), "--output-format", "json",
           "--json-schema", json.dumps(HANDIN_SCHEMA),
           "--permission-mode", cfg["permission_mode"], "--permission-prompts", "none",
           "--no-session-persistence", "--allowedTools"] + tools
    if cfg.get("poll_model"):
        cmd += ["--model", cfg["poll_model"]]
    return cmd + list(cfg.get("extra_poll_args") or [])


def poll_cmd(cfg, known=()):
    cmd = [cfg["claude_bin"], "-p", poll_prompt(cfg, known), "--output-format", "json",
           "--json-schema", json.dumps(POLL_SCHEMA),
           "--permission-mode", cfg["permission_mode"], "--permission-prompts", "none",
           "--no-session-persistence",
           "--allowedTools", "mcp__%s__list_tickets" % cfg["mrm_server"],
           "mcp__%s__whoami" % cfg["mrm_server"], "mcp__%s__presentation_summary" % cfg["mrm_server"]]
    if cfg.get("poll_model"):
        cmd += ["--model", cfg["poll_model"]]
    return cmd + list(cfg.get("extra_poll_args") or [])


SHOWCASES_SCHEMA = {
    "type": "object",
    "properties": {"showcases": {"type": "array", "items": {
        "type": "object",
        "properties": {"ticket_id": {"type": "string"}, "slug": {"type": ["string", "null"]}},
        "required": ["ticket_id", "slug"]}}},
    "required": ["showcases"],
}


def showcases_prompt(cfg, ids):
    return (
        "For each of these MRM ticket ids call mcp__%s__presentation_summary once with that ticket_id (load "
        "the tool with ToolSearch if it is deferred):\n%s\n"
        "Return one row per id: the ticket_id as given and the answer's `slug`, or null when the answer has "
        "no slug or the call fails (do not retry). Call no other tools and change nothing."
        % (cfg["mrm_server"], "\n".join("- " + i for i in ids)))


DESIGNER_TICKETS = 10     # this many tickets as the board's designer ...
DESIGNER_DAYS = 180       # ... in this many days make a designer (an account manager holds one or two now and then)

DESIGNERS_SCHEMA = {
    "type": "object",
    "properties": {"people": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "string"}, "name": {"type": "string"}, "email": {"type": ["string", "null"]},
                       "tickets": {"type": "integer"}},
        "required": ["id", "name", "email", "tickets"]}}},
    "required": ["people"],
}


def designers_prompt(cfg):
    """MRM has no list of designers: count each person's tickets as the designer of the first design board."""
    since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - DESIGNER_DAYS * 86400))
    return (
        "Count the design tickets of everyone in MRM. Load the tools with ToolSearch if they are deferred.\n"
        "1. Call mcp__%(s)s__team_workload once: it lists the people (user_id, name).\n"
        "2. For EVERY person of that answer call mcp__%(s)s__list_tickets with space='%(space)s', designer=<their "
        "user_id>, created_after='%(since)s', include_done=true, limit=%(n)d.\n"
        "Return one row per person who has at least one ticket there: `id`, `name` and `email` exactly as the row's "
        "`space.designer` gives them, and `tickets` = the answer's `count`. Nothing invented. Call no other tools and "
        "change nothing."
        % {"s": cfg["mrm_server"], "space": boards(cfg)[0]["space"], "since": since, "n": DESIGNER_TICKETS})


def designers_cmd(cfg):
    """One read-only run a day that lists MRM's designers, for the panel's person picker."""
    cmd = [cfg["claude_bin"], "-p", designers_prompt(cfg), "--output-format", "json",
           "--json-schema", json.dumps(DESIGNERS_SCHEMA),
           "--permission-mode", cfg["permission_mode"], "--permission-prompts", "none",
           "--no-session-persistence",
           "--allowedTools", "mcp__%s__team_workload" % cfg["mrm_server"], "mcp__%s__list_tickets" % cfg["mrm_server"]]
    if cfg.get("poll_model"):
        cmd += ["--model", cfg["poll_model"]]
    return cmd + list(cfg.get("extra_poll_args") or [])


def showcases_cmd(cfg, ids):
    """One read-only run that looks up the showcase of tickets handed in before Sofia kept it."""
    cmd = [cfg["claude_bin"], "-p", showcases_prompt(cfg, ids), "--output-format", "json",
           "--json-schema", json.dumps(SHOWCASES_SCHEMA),
           "--permission-mode", cfg["permission_mode"], "--permission-prompts", "none",
           "--no-session-persistence",
           "--allowedTools", "mcp__%s__presentation_summary" % cfg["mrm_server"]]
    if cfg.get("poll_model"):
        cmd += ["--model", cfg["poll_model"]]
    return cmd + list(cfg.get("extra_poll_args") or [])


def protocol_for(ticket):
    if ad_audit(ticket):
        return PROTOCOL.replace(KIT_DECIDES, AD_DECIDES)
    return PROTOCOL.replace(KIT_DECIDES, KIT_DECIDES + AD_UNREAD) if ticket.get("brief_unread") else PROTOCOL


def build_cmd(cfg, ticket, prompt, resume, no_mrm=False):
    """no_mrm: a run a client's message started (War Room) gets none of the MRM connector's tools; the hand-in
    stays Sofia's own run (handin_cmd)."""
    protocol = protocol_for(ticket)
    cmd = [cfg["claude_bin"], "-p", prompt, "--output-format", "json",
           "--permission-mode", cfg["permission_mode"], "--permission-prompts", "none",
           "--append-system-prompt", protocol if mode_of(cfg, ticket) == "manual" else protocol + "\n\n" + AUTO]
    if no_mrm:
        cmd += ["--disallowedTools", "mcp__%s" % cfg["mrm_server"]]
    if resume:
        cmd += ["--resume", ticket["session_id"]]
    else:
        cmd += ["--session-id", ticket["session_id"], "--name", "Sofia · " + ticket["title"]]
    if cfg.get("chrome"):
        cmd.append("--chrome")
    if cfg.get("build_model"):
        cmd += ["--model", cfg["build_model"]]
    return cmd + list(cfg.get("extra_build_args") or [])


def start(cmd, cwd, out_path, mode=None):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    out = open(out_path, "wb")
    err = open(out_path + ".log", "wb")
    # `claude -p` stops background subagents 10 minutes after the session's last message and exits
    # (2026-11-21, Cars.com: the publisher was cut mid-check, no link was sent). 0 = wait for them.
    # SOFIA_RUN=1: banner-kit's hooks/sofia_guard.py denies every kit / plugin change in this session (2026-11-25).
    env = dict(os.environ, CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS="0", SOFIA_RUN="1")
    if mode:   # banner-kit: in auto mode an open point never waits for an answer (references/mrm-ticket.md)
        env["SOFIA_MODE"] = mode
    extra = {"start_new_session": True}
    if WINDOWS:
        # no console window per session, its own process group (killed as a tree by kill_tree), files read as
        # UTF-8 by every Python the session starts (banner-kit's hooks: Cyrillic rules, cp1252 otherwise)
        env["PYTHONUTF8"] = "1"
        extra = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
        cmd = [shutil.which(cmd[0]) or cmd[0]] + list(cmd[1:])   # claude.exe / claude.cmd from PATH
    try:
        return subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                env=env, **extra)
    finally:
        out.close()
        err.close()


def pid_alive(pid):
    """Is this process still running? (Windows: os.kill(pid, 0) would END it, so ask the system instead.)"""
    if not pid:
        return False
    if WINDOWS:
        import ctypes
        k32 = ctypes.windll.kernel32
        handle = k32.OpenProcess(0x1000, False, int(pid))   # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        try:
            return bool(k32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
        finally:
            k32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except (OSError, TypeError):
        return False


def boot_time():
    """When this computer last started (epoch seconds), or None when the system does not say.

    Windows: GetTickCount64 (milliseconds since the start; a Fast Startup shutdown does not reset it, a restart
    does); Linux: /proc/uptime; macOS: sysctl kern.boottime."""
    try:
        if WINDOWS:
            import ctypes
            ticks = ctypes.windll.kernel32.GetTickCount64
            ticks.restype = ctypes.c_ulonglong
            return time.time() - ticks() / 1000.0
        if os.path.exists("/proc/uptime"):
            with open("/proc/uptime") as f:
                return time.time() - float(f.read().split()[0])
        out = subprocess.run(["sysctl", "-n", "kern.boottime"], capture_output=True, text=True, timeout=5).stdout
        m = re.search(r"\bsec\s*=\s*(\d+)", out)   # { sec = 1765190000, usec = 0 } Mon Dec  8 …
        return float(m.group(1)) if m else None
    except Exception:
        return None


def kill_tree(pid):
    """Stop a session with everything it started (macOS: its process group; Windows: its process tree)."""
    if not pid:
        return
    if WINDOWS:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        return
    try:
        os.killpg(pid, signal.SIGTERM)
    except (OSError, TypeError):
        pass


def read_result(out_path):
    """The last JSON object Claude Code printed, or None."""
    try:
        with open(out_path, encoding="utf-8", errors="replace") as f:
            raw = f.read().strip()
    except OSError:
        return None
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
        for line in reversed(raw.splitlines()):
            try:
                data = json.loads(line)
                break
            except ValueError:
                continue
    if isinstance(data, list):
        results = [d for d in data if isinstance(d, dict) and d.get("type") == "result"]
        data = results[-1] if results else None
    return data if isinstance(data, dict) else None


def tail(file_path, limit=600):
    try:
        with open(file_path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()[-limit:]
    except OSError:
        return ""


LIMIT_RE = re.compile(r"hit your .{0,40}limit|usage limit|rate limit|limit reached|out of (extra )?usage",
                      re.I)


def is_limit(text):
    """Did Claude Code stop because the account ran out of its usage limit?"""
    return bool(LIMIT_RE.search(text or ""))


STATUS_RE = re.compile(r"^\s*SOFIA_STATUS:\s*(\w+)\s*$", re.M | re.I)
LINK_RE = re.compile(r"^\s*SOFIA_LINK:\s*(\S+)\s*$", re.M | re.I)


def parse_answer(result, exit_code):
    """-> (status, link, text). status: done | question | failed | unfinished | manual.

    unfinished = the session ended its turn WITHOUT the SOFIA_STATUS line and without a link: it
    stopped in the middle ("waiting for the publisher…"), it did not ask the user anything."""
    if not result:
        return "failed", None, ""
    text = result.get("result") or ""
    if not isinstance(text, str):
        text = json.dumps(text, ensure_ascii=False)
    status_m = STATUS_RE.search(text)
    link_m = LINK_RE.search(text)
    link = link_m.group(1) if link_m and link_m.group(1).startswith("http") else None
    clean = LINK_RE.sub("", STATUS_RE.sub("", text)).strip()
    if result.get("is_error") or exit_code not in (0, None):
        return "failed", link, clean
    status = status_m.group(1).lower() if status_m else ("done" if link else "unfinished")
    if status not in ("done", "question", "failed", "unfinished", "manual"):
        status = "question"
    return status, link, clean


def transcript_path(session_id):
    """Where Claude Code keeps this session's own record of its work."""
    base = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude"))
    found = glob.glob(os.path.join(base, "projects", "*", session_id + ".jsonl"))
    return found[0] if found else None


ROLES = {"banner-kit-researcher": "brand research", "banner-unit-builder": "unit builder",
         "banner-set-builder": "set builder", "banner-qa-reviewer": "QA review",
         "banner-art-director": "art director", "banner-flow-publisher": "Flow publishing",
         "banner-learner": "kit rule"}


def agents(session_id):
    """-> the session's subagents, oldest first: [{role, what, done, started, last}].

    Read from the .meta.json files Claude Code writes beside each subagent's transcript."""
    main = transcript_path(session_id) if session_id else None
    if not main:
        return []
    found = []
    for meta_path in glob.glob(os.path.join(main[:-len(".jsonl")], "subagents", "*.meta.json")):
        try:
            with open(meta_path, encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            continue
        log_path = meta_path[:-len(".meta.json")] + ".jsonl"
        try:
            st = os.stat(log_path)
        except OSError:
            st = os.stat(meta_path)
        kind = (meta.get("agentType") or "agent").split(":")[-1]
        found.append({"role": ROLES.get(kind, kind), "what": (meta.get("description") or "").strip(),
                      "done": bool(meta.get("finished")),
                      "started": getattr(st, "st_birthtime", st.st_mtime), "last": st.st_mtime})
    return sorted(found, key=lambda a: a["started"])


def progress(session_id):
    """-> (time of the session's last sign of life, what it last said or did).

    Reads only files Claude Code already writes, so watching costs no tokens.
    """
    main = transcript_path(session_id) if session_id else None
    if not main:
        return None, None
    files = [main] + glob.glob(os.path.join(main[:-len(".jsonl")], "**", "*.jsonl"), recursive=True)
    last = max(os.path.getmtime(f) for f in files if os.path.exists(f))
    said = did = None
    try:
        with open(main, "rb") as f:
            f.seek(max(0, os.path.getsize(main) - 400000))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return last, None
    for line in reversed(lines):
        try:
            msg = json.loads(line).get("message") or {}
        except (ValueError, AttributeError):
            continue
        if msg.get("role") != "assistant" or not isinstance(msg.get("content"), list):
            continue
        for block in reversed(msg["content"]):
            if block.get("type") == "text" and block.get("text", "").strip() and not said:
                said = block["text"].strip()
            elif block.get("type") == "tool_use" and not did:
                did = (block.get("input") or {}).get("description")
        if said:
            break
    text = said or did
    if text:
        text = STATUS_RE.sub("", LINK_RE.sub("", text)).strip()[:500]
    return last, text
